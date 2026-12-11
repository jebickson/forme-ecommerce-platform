import asyncio
import hashlib
import json
from decimal import Decimal
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from redis.asyncio import Redis

from app.config import settings
from app.products import ProductClient, ProductNotFound
from app.schemas import (
    CartAddRequest,
    CartLine,
    CartQuantityRequest,
    CartRecord,
    CartResponse,
    GuestCartMergeRequest,
)

_READ_CART = """
local items = redis.call('HVALS', KEYS[1])
if #items == 0 then return {'', items} end
local version = redis.call('GET', KEYS[2])
if not version then
  version = ARGV[1]
  local ttl = redis.call('PTTL', KEYS[1])
  if ttl > 0 then
    redis.call('PSETEX', KEYS[2], ttl, version)
  else
    redis.call('SET', KEYS[2], version, 'EX', ARGV[2])
  end
end
return {version, items}
"""

_CLEAR_CHECKOUT = """
if redis.call('GET', KEYS[2]) ~= ARGV[1] then return 0 end
redis.call('DEL', KEYS[1], KEYS[2])
return 1
"""

_MUTATE_ITEM = """
local raw = redis.call('HGET', KEYS[1], ARGV[1])
local current = nil
if raw then current = cjson.decode(raw) end
if ARGV[4] == 'set' and not current then return {-3} end
local requested = tonumber(ARGV[3])
local quantity = requested
if ARGV[4] == 'add' and current then
  quantity = tonumber(current.quantity) + requested
end
local incoming = cjson.decode(ARGV[2])
local stock = tonumber(incoming.product.stock_quantity)
if quantity > stock then return {-1, stock} end
if not current and redis.call('HLEN', KEYS[1]) >= tonumber(ARGV[5]) then
  return {-2}
end
incoming.quantity = quantity
redis.call('HSET', KEYS[1], ARGV[1], cjson.encode(incoming))
redis.call('EXPIRE', KEYS[1], tonumber(ARGV[6]))
redis.call('SET', KEYS[2], ARGV[7], 'EX', ARGV[6])
return {1}
"""

_REMOVE_ITEM = """
if redis.call('HDEL', KEYS[1], ARGV[1]) == 1 then
  local ttl = redis.call('PTTL', KEYS[1])
  if ttl > 0 then
    redis.call('PSETEX', KEYS[2], ttl, ARGV[2])
  elseif ttl == -1 then
    redis.call('SET', KEYS[2], ARGV[2], 'EX', ARGV[3])
  else
    redis.call('DEL', KEYS[2])
  end
end
return 1
"""

_REFRESH_SNAPSHOTS = """
for index = 1, #ARGV - 1 do
  local incoming = cjson.decode(ARGV[index])
  local product_id = incoming.product.id
  local raw = redis.call('HGET', KEYS[1], product_id)
  if raw then
    local current = cjson.decode(raw)
    incoming.quantity = current.quantity
    redis.call('HSET', KEYS[1], product_id, cjson.encode(incoming))
  end
end
redis.call('EXPIRE', KEYS[1], tonumber(ARGV[#ARGV]))
redis.call('EXPIRE', KEYS[2], tonumber(ARGV[#ARGV]))
return 1
"""

_MERGE_GUEST_CART = """
local previous = redis.call('GET', KEYS[2])
if previous then
  if previous == ARGV[1] then return {0} end
  return {-3}
end
local incoming_items = cjson.decode(ARGV[2])
local updates = {}
local existing_count = redis.call('HLEN', KEYS[1])
local added_count = 0
for index = 1, #incoming_items do
  local incoming = incoming_items[index]
  local product_id = incoming.product.id
  local raw = redis.call('HGET', KEYS[1], product_id)
  local current = nil
  if raw then current = cjson.decode(raw) else added_count = added_count + 1 end
  local quantity = tonumber(incoming.quantity)
  if current then quantity = tonumber(current.quantity) + quantity end
  local stock = tonumber(incoming.product.stock_quantity)
  if quantity > stock then return {-1, stock, product_id} end
  incoming.quantity = quantity
  updates[#updates + 1] = {product_id, cjson.encode(incoming)}
end
if existing_count + added_count > tonumber(ARGV[4]) then return {-2} end
for index = 1, #updates do
  redis.call('HSET', KEYS[1], updates[index][1], updates[index][2])
end
if #updates > 0 then
  redis.call('EXPIRE', KEYS[1], tonumber(ARGV[3]))
  redis.call('SET', KEYS[3], ARGV[5], 'EX', ARGV[3])
end
redis.call('SET', KEYS[2], ARGV[1], 'EX', tonumber(ARGV[3]))
return {1}
"""


class CartService:
    def __init__(
        self,
        redis: Redis,
        products: ProductClient,
        user_id: UUID,
    ) -> None:
        self._redis = redis
        self._products = products
        self._key = f"{settings.cart_key_prefix}:{user_id}"
        self._version_key = f"{self._key}:checkout-version"

    async def get_cart(self, refresh_products: bool = True) -> CartResponse:
        version, records = await self._read_records()
        if refresh_products and records:
            refreshed = await asyncio.gather(
                *(self._refresh_record(record) for record in records)
            )
            if refreshed:
                await self._redis.eval(
                    _REFRESH_SNAPSHOTS,
                    2,
                    self._key,
                    self._version_key,
                    *(
                        [record.model_dump_json() for record in refreshed]
                        + [settings.cart_ttl_seconds]
                    ),
                )
                version, records = await self._read_records()
        return self._response(records, version)

    async def add_item(self, request: CartAddRequest) -> CartResponse:
        product = await self._products.get_product(str(request.product_id))
        incoming = CartRecord(product=product, quantity=request.quantity)
        result = await self._redis.eval(
            _MUTATE_ITEM,
            2,
            self._key,
            self._version_key,
            str(request.product_id),
            incoming.model_dump_json(),
            request.quantity,
            "add",
            settings.max_cart_items,
            settings.cart_ttl_seconds,
            str(uuid4()),
        )
        self._check_mutation_result(result)
        return await self.get_cart(refresh_products=False)

    async def update_quantity(
        self,
        product_id: UUID,
        request: CartQuantityRequest,
    ) -> CartResponse:
        product = await self._products.get_product(str(product_id))
        incoming = CartRecord(product=product, quantity=request.quantity)
        result = await self._redis.eval(
            _MUTATE_ITEM,
            2,
            self._key,
            self._version_key,
            str(product_id),
            incoming.model_dump_json(),
            request.quantity,
            "set",
            settings.max_cart_items,
            settings.cart_ttl_seconds,
            str(uuid4()),
        )
        self._check_mutation_result(result)
        return await self.get_cart(refresh_products=False)

    async def remove_item(self, product_id: UUID) -> CartResponse:
        await self._redis.eval(
            _REMOVE_ITEM, 2, self._key, self._version_key, str(product_id),
            str(uuid4()), settings.cart_ttl_seconds,
        )
        return await self.get_cart(refresh_products=False)

    async def clear(self) -> CartResponse:
        await self._redis.delete(self._key, self._version_key)
        return self._response([])

    async def clear_checkout(self, version: UUID) -> bool:
        return bool(await self._redis.eval(
            _CLEAR_CHECKOUT, 2, self._key, self._version_key, str(version),
        ))

    async def merge_guest_cart(
        self,
        request: GuestCartMergeRequest,
    ) -> CartResponse:
        merge_key = f"{self._key}:merge:{request.merge_id}"
        values = sorted(
            (
                {"product_id": str(item.product_id), "quantity": item.quantity}
                for item in request.items
            ),
            key=lambda item: item["product_id"],
        )
        fingerprint = hashlib.sha256(
            json.dumps(values, separators=(",", ":"), sort_keys=True).encode()
        ).hexdigest()
        previous = await self._redis.get(merge_key)
        if previous is not None:
            if previous != fingerprint:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="This merge ID was already used for a different guest cart.",
                )
            return await self.get_cart(refresh_products=False)

        products = await asyncio.gather(
            *(
                self._products.get_product(str(item.product_id))
                for item in request.items
            )
        )
        records = [
            CartRecord(product=product, quantity=item.quantity)
            for item, product in zip(request.items, products, strict=True)
        ]

        result = await self._redis.eval(
            _MERGE_GUEST_CART,
            3,
            self._key,
            merge_key,
            self._version_key,
            fingerprint,
            json.dumps(
                [record.model_dump(mode="json") for record in records],
                separators=(",", ":"),
            ),
            settings.cart_ttl_seconds,
            settings.max_cart_items,
            str(uuid4()),
        )
        self._check_merge_result(result)
        return await self.get_cart(refresh_products=False)

    async def _refresh_record(self, record: CartRecord) -> CartRecord:
        try:
            product = await self._products.get_product(str(record.product.id))
        except ProductNotFound:
            product = record.product.model_copy(update={"stock_quantity": 0})
            return record.model_copy(
                update={"product": product, "is_available": False}
            )
        return record.model_copy(
            update={"product": product, "is_available": True}
        )

    async def _read_records(self) -> tuple[UUID | None, list[CartRecord]]:
        version, stored = await self._redis.eval(
            _READ_CART, 2, self._key, self._version_key, str(uuid4()), settings.cart_ttl_seconds,
        )
        records = [CartRecord.model_validate_json(value) for value in stored]
        return (UUID(version) if version else None,
                sorted(records, key=lambda record: record.product.name.casefold()))

    @staticmethod
    def _response(records: list[CartRecord], version: UUID | None = None) -> CartResponse:
        lines: list[CartLine] = []
        subtotal = Decimal("0.00")
        for record in records:
            line_subtotal = (record.product.price * record.quantity).quantize(
                Decimal("0.01")
            )
            subtotal += line_subtotal
            lines.append(
                CartLine(
                    product=record.product,
                    quantity=record.quantity,
                    is_available=record.is_available,
                    line_subtotal=line_subtotal,
                )
            )
        return CartResponse(
            items=lines,
            subtotal=subtotal.quantize(Decimal("0.01")),
            item_count=sum(record.quantity for record in records),
            checkout_version=version,
        )

    @staticmethod
    def _check_mutation_result(result: list[object]) -> None:
        status_code = int(result[0])
        if status_code == -1:
            stock = int(result[1])
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Requested quantity exceeds available stock ({stock}).",
            )
        if status_code == -2:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Your cart contains the maximum number of different products.",
            )
        if status_code == -3:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="This product is not in your cart.",
            )

    @staticmethod
    def _check_merge_result(result: list[object]) -> None:
        status_code = int(result[0])
        if status_code == -1:
            stock = int(result[1])
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Requested quantity exceeds available stock ({stock}).",
            )
        if status_code == -2:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Your cart contains the maximum number of different products.",
            )
        if status_code == -3:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This merge ID was already used for a different guest cart.",
            )
