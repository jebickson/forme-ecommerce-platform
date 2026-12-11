from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from app.cart import CartService
from app.dependencies import Products, RedisClient, UserId
from app.schemas import (
    CartAddRequest,
    CartQuantityRequest,
    CartResponse,
    CheckoutClearRequest,
    GuestCartMergeRequest,
)

router = APIRouter(prefix="/cart", tags=["Cart"])


def get_cart_service(
    redis: RedisClient,
    products: Products,
    user_id: UserId,
) -> CartService:
    return CartService(redis=redis, products=products, user_id=user_id)


Cart = Annotated[CartService, Depends(get_cart_service)]


@router.get("", response_model=CartResponse, summary="Get the authenticated cart")
async def get_cart(cart: Cart) -> CartResponse:
    return await cart.get_cart()


@router.post(
    "/items",
    response_model=CartResponse,
    status_code=status.HTTP_200_OK,
    summary="Add a product to the authenticated cart",
)
async def add_item(request: CartAddRequest, cart: Cart) -> CartResponse:
    return await cart.add_item(request)


@router.put(
    "/items/{product_id}",
    response_model=CartResponse,
    summary="Set a product quantity",
)
async def update_quantity(
    product_id: UUID,
    request: CartQuantityRequest,
    cart: Cart,
) -> CartResponse:
    return await cart.update_quantity(product_id, request)


@router.delete(
    "/items/{product_id}",
    response_model=CartResponse,
    summary="Remove a product from the authenticated cart",
)
async def remove_item(product_id: UUID, cart: Cart) -> CartResponse:
    return await cart.remove_item(product_id)


@router.delete("", response_model=CartResponse, summary="Clear the authenticated cart")
async def clear_cart(cart: Cart) -> CartResponse:
    return await cart.clear()


@router.post("/checkout-clear", status_code=status.HTTP_204_NO_CONTENT, include_in_schema=False)
async def clear_checkout_cart(request: CheckoutClearRequest, cart: Cart) -> None:
    if not await cart.clear_checkout(request.version):
        raise HTTPException(status_code=409, detail="The shopping bag changed during checkout.")


@router.post(
    "/merge",
    response_model=CartResponse,
    summary="Idempotently merge a guest cart",
    description=(
        "Guest quantities are added to the authenticated cart once per merge ID. "
        "Repeating the same merge does not duplicate items."
    ),
)
async def merge_guest_cart(
    request: GuestCartMergeRequest,
    cart: Cart,
) -> CartResponse:
    return await cart.merge_guest_cart(request)
