import hashlib
import json
import logging
import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import httpx
from shop_resilience import ResilientClient
import numpy as np
from fastapi import HTTPException
from redis.asyncio import Redis
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import Category, Product, ProductInteraction, RecommendationConfig, RecommendationPreference
from app.schemas import ProductResponse

logger = logging.getLogger(__name__)
DEFAULT_CONFIG: dict[str, Any] = {
    "sections": {"home": True, "similar": True, "frequently_bought": True, "recently_viewed": True},
    "limits": {"home": 8, "similar": 6, "frequently_bought": 4},
    "weights": {"content": 0.45, "behavior": 0.35, "popularity": 0.20},
}
_model_fingerprint: str | None = None
_model_ids: list[UUID] = []
_model_matrix = None


class RecommendationService:
    def __init__(self, db: AsyncSession, cache: Redis | None) -> None:
        self.db = db
        self.cache = cache

    async def _cached(self, key: str) -> Any | None:
        if self.cache is None:
            return None
        try:
            value = await self.cache.get(key)
            return json.loads(value) if value else None
        except Exception:
            logger.info("Recommendation cache unavailable; computing live result")
            return None

    async def _store(self, key: str, value: Any, ttl: int = 300) -> None:
        if self.cache is None:
            return
        try:
            await self.cache.set(key, json.dumps(value, separators=(",", ":")), ex=ttl)
        except Exception:
            logger.info("Recommendation cache unavailable; result was not cached")

    async def invalidate_user(self, user_id: UUID) -> None:
        if self.cache is None:
            return
        try:
            async for key in self.cache.scan_iter(match=f"rec:v1:user:{user_id}:*"):
                await self.cache.delete(key)
        except Exception:
            logger.info("Recommendation cache invalidation deferred to expiry")

    async def invalidate_all(self) -> None:
        if self.cache is None:
            return
        try:
            async for key in self.cache.scan_iter(match="rec:v1:*"):
                await self.cache.delete(key)
        except Exception:
            logger.info("Recommendation cache invalidation deferred to expiry")

    async def config(self) -> dict[str, Any]:
        row = await self.db.get(RecommendationConfig, 1)
        if row is None:
            return json.loads(json.dumps(DEFAULT_CONFIG))
        return {"sections": row.sections, "limits": row.limits, "weights": row.weights}

    async def set_config(self, value: dict[str, Any], admin_id: UUID) -> dict[str, Any]:
        known_sections = set(DEFAULT_CONFIG["sections"])
        known_limits = set(DEFAULT_CONFIG["limits"])
        known_weights = set(DEFAULT_CONFIG["weights"])
        if set(value.get("sections", {})) - known_sections or set(value.get("limits", {})) - known_limits or set(value.get("weights", {})) - known_weights:
            raise HTTPException(422, "Unknown recommendation setting.")
        merged = await self.config()
        merged["sections"].update(value.get("sections", {}))
        merged["limits"].update(value.get("limits", {}))
        merged["weights"].update(value.get("weights", {}))
        limits = merged["limits"]
        if any(not isinstance(v, int) or v < 1 or v > 24 for v in limits.values()):
            raise HTTPException(422, "Recommendation limits must be between 1 and 24.")
        weights = merged["weights"]
        if any(not isinstance(v, (int, float)) or v < 0 or v > 1 for v in weights.values()):
            raise HTTPException(422, "Recommendation weights must be between 0 and 1.")
        if not 0.99 <= sum(weights.values()) <= 1.01:
            raise HTTPException(422, "Recommendation scoring weights must add up to 1.")
        row = await self.db.get(RecommendationConfig, 1)
        if row is None:
            row = RecommendationConfig(id=1, **merged)
            self.db.add(row)
        else:
            row.sections, row.limits, row.weights = merged["sections"], limits, weights
        from app.models import AdminAuditLog
        self.db.add(AdminAuditLog(actor_id=admin_id, action="recommendations.config_updated", entity_type="recommendations", entity_id=UUID(int=1), details=merged))
        await self.db.flush()
        await self.invalidate_all()
        return merged

    async def preference(self, user_id: UUID) -> bool:
        row = await self.db.get(RecommendationPreference, user_id)
        return row.personalized_enabled if row else True

    async def set_preference(self, user_id: UUID, enabled: bool) -> bool:
        row = await self.db.get(RecommendationPreference, user_id)
        if row is None:
            row = RecommendationPreference(user_id=user_id, personalized_enabled=enabled)
            self.db.add(row)
        else:
            row.personalized_enabled = enabled
        await self.db.flush()
        await self.invalidate_user(user_id)
        return enabled

    async def _catalog(self) -> list[tuple[Product, Category | None]]:
        rows = await self.db.execute(select(Product, Category).outerjoin(Category, Category.id == Product.category_id).where(Product.is_active.is_(True), Product.is_published.is_(True)))
        return list(rows.all())

    async def _vector_model(self) -> tuple[list[UUID], Any]:
        global _model_fingerprint, _model_ids, _model_matrix
        products = (await self.db.execute(select(Product.id, Product.updated_at, Product.is_active, Product.is_published).order_by(Product.id))).all()
        categories = (await self.db.execute(select(Category.id, Category.updated_at).order_by(Category.id))).all()
        stamp = ";".join(
            [f"p:{product_id}:{updated_at}:{is_active}:{is_published}" for product_id, updated_at, is_active, is_published in products]
            + [f"c:{category_id}:{updated_at}" for category_id, updated_at in categories]
        )
        fingerprint = hashlib.sha1(stamp.encode(), usedforsecurity=False).hexdigest()
        if fingerprint != _model_fingerprint:
            catalog = await self._catalog()
            ids = [product.id for product, _ in catalog]
            docs = [" ".join(filter(None, [product.name, product.description, category.name if category else None, category.description if category else None, " ".join(product.tags or []), " ".join(f"{key} {value}" for key, value in (product.attributes or {}).items())])) for product, category in catalog]
            if docs:
                vectorizer = TfidfVectorizer(stop_words="english", max_features=4096, ngram_range=(1, 2), sublinear_tf=True)
                try:
                    matrix = vectorizer.fit_transform(docs)
                except ValueError:
                    matrix = None
            else:
                matrix = None
            _model_fingerprint, _model_ids, _model_matrix = fingerprint, ids, matrix
        return _model_ids, _model_matrix

    async def _service_json(self, url: str, *, token: str | None = None) -> dict[str, Any]:
        headers = {"X-Service-Token": settings.product_to_order_token or settings.internal_service_token}
        if token:
            headers["Authorization"] = f"Bearer {token}"
            headers.pop("X-Service-Token", None)
        try:
            async with ResilientClient(dependency="order-service", timeout=httpx.Timeout(2.5, connect=1)) as client:
                response = await client.get(url, headers=headers)
            if response.status_code >= 400:
                return {}
            value = response.json()
            return value if isinstance(value, dict) else {}
        except (httpx.HTTPError, ValueError):
            return {}

    async def _purchase_ids(self, user_id: UUID) -> list[UUID]:
        value = await self._service_json(f"{settings.order_service_url.rstrip('/')}/internal/recommendations/customer/{user_id}")
        try:
            return [UUID(x) for x in value.get("product_ids", [])]
        except (ValueError, TypeError):
            return []

    async def _wishlist_ids(self, token: str) -> list[UUID]:
        value: Any = None
        try:
            async with ResilientClient(dependency="user-service", timeout=httpx.Timeout(2.5, connect=1)) as client:
                response = await client.get(f"{settings.user_service_url.rstrip('/')}/wishlist", headers={"Authorization": f"Bearer {token}"})
            if response.status_code == 200:
                value = response.json()
            if not isinstance(value, list):
                return []
            return [UUID(str(x)) for x in value]
        except (httpx.HTTPError, ValueError, TypeError):
            return []

    async def _co_purchase_scores(self, product_ids: list[UUID]) -> dict[UUID, float]:
        seeds = list(dict.fromkeys(product_ids))[:3]
        if not seeds:
            return {}
        responses = await asyncio.gather(*(
            self._service_json(f"{settings.order_service_url.rstrip('/')}/internal/recommendations/product/{product_id}/frequently-bought-together?limit=30")
            for product_id in seeds
        ))
        scores: dict[UUID, float] = {}
        for response in responses:
            for item in response.get("items", []):
                try:
                    candidate = UUID(item["product_id"])
                    scores[candidate] = scores.get(candidate, 0.0) + float(item["orders"])
                except (KeyError, ValueError, TypeError):
                    continue
        maximum = max(scores.values(), default=0.0)
        return {product_id: score / maximum for product_id, score in scores.items()} if maximum else {}

    async def _product_map(self, ids: set[UUID], *, limit: int, available_only: bool = True) -> list[Product]:
        if not ids:
            return []
        query = select(Product).where(Product.id.in_(ids), Product.is_active.is_(True), Product.is_published.is_(True))
        if available_only:
            query = query.where(Product.stock_quantity > 0)
        products = list((await self.db.scalars(query)).all())
        return products[:limit]

    async def trending(self, limit: int = 8) -> list[Product]:
        if not (await self.config())["sections"].get("home", True):
            return []
        key = f"rec:v1:trending:{limit}"
        cached = await self._cached(key)
        if cached is not None:
            return [ProductResponse.model_validate(p) for p in cached]
        since = datetime.now(UTC) - timedelta(days=30)
        rows = await self.db.execute(
            select(ProductInteraction.product_id, func.sum(
                case((ProductInteraction.event_type == "click", 3), (ProductInteraction.event_type == "view", 1), else_=0)
            ).label("score"))
            .where(ProductInteraction.created_at >= since, ProductInteraction.event_type.in_(["click", "view"]))
            .group_by(ProductInteraction.product_id)
            .order_by(func.sum(case((ProductInteraction.event_type == "click", 3), (ProductInteraction.event_type == "view", 1), else_=0)).desc())
            .limit(100)
        )
        ranked = [(row.product_id, int(row.score or 0)) for row in rows]
        if not ranked:
            sales = await self._service_json(f"{settings.order_service_url.rstrip('/')}/internal/recommendations/trending?limit=100")
            ranked = [(UUID(item["product_id"]), int(item["quantity"])) for item in sales.get("items", []) if item.get("product_id")]
        products = await self._product_map({product_id for product_id, _ in ranked}, limit=100)
        by_id = {product.id: product for product in products}
        ordered = [by_id[product_id] for product_id, _ in ranked if product_id in by_id][:limit]
        result = [ProductResponse.model_validate(p).model_dump(mode="json") for p in ordered]
        await self._store(key, result, 180)
        return ordered

    async def personalized(self, user_id: UUID, token: str, limit: int = 8) -> dict[str, Any]:
        enabled = await self.preference(user_id)
        config = await self.config()
        if not config["sections"].get("home", True):
            return {"items": [], "personalized": False, "disabled": True}
        limit = min(limit, config["limits"].get("home", 8))
        if not enabled:
            return {"items": [ProductResponse.model_validate(p) for p in await self.trending(limit)], "personalized": False, "disabled": True}
        interactions = await self.db.execute(
            select(ProductInteraction.product_id, ProductInteraction.event_type)
            .where(ProductInteraction.user_id == user_id, ProductInteraction.event_type.in_(["view", "click"]))
            .order_by(ProductInteraction.created_at.desc()).limit(40)
        )
        events = list(interactions.all())
        purchase_ids, wishlist_ids = await asyncio.gather(self._purchase_ids(user_id), self._wishlist_ids(token))
        seed_weights: dict[UUID, float] = {}
        for product_id, event_type in events:
            seed_weights[product_id] = max(seed_weights.get(product_id, 0), 3.0 if event_type == "click" else 1.0)
        for product_id in purchase_ids:
            seed_weights[product_id] = seed_weights.get(product_id, 0) + 2.0
        for product_id in wishlist_ids:
            seed_weights[product_id] = seed_weights.get(product_id, 0) + 2.5
        if not seed_weights:
            return {"items": [ProductResponse.model_validate(p) for p in await self.trending(limit)], "personalized": False, "disabled": False}
        seed_signature = ";".join(f"{product_id}:{weight:.2f}" for product_id, weight in sorted(seed_weights.items(), key=lambda entry: str(entry[0])))
        cache_digest = hashlib.sha1(seed_signature.encode(), usedforsecurity=False).hexdigest()[:16]
        cache_key = f"rec:v1:user:{user_id}:home:{limit}:{cache_digest}"
        cached = await self._cached(cache_key)
        if cached is not None:
            return {"items": [ProductResponse.model_validate(p) for p in cached], "personalized": True, "disabled": False}
        ids, matrix = await self._vector_model()
        behavioral = await self._co_purchase_scores(purchase_ids)
        scores: dict[UUID, float] = {}
        if matrix is not None and seed_weights:
            index = {product_id: i for i, product_id in enumerate(ids)}
            valid_seeds = [(index[product_id], weight) for product_id, weight in seed_weights.items() if product_id in index]
            if valid_seeds:
                seed = np.average(matrix[[i for i, _ in valid_seeds]].toarray(), axis=0, weights=[w for _, w in valid_seeds]).reshape(1, -1)
                sims = cosine_similarity(seed, matrix).ravel()
                scores.update({product_id: float(sims[i]) for i, product_id in enumerate(ids)})
        # Actual interactions provide a small popularity prior, while paid purchases and wishlist are stronger seeds.
        recent = await self.db.execute(
            select(ProductInteraction.product_id, func.count().label("events"))
            .where(ProductInteraction.created_at >= datetime.now(UTC) - timedelta(days=30))
            .group_by(ProductInteraction.product_id).limit(200)
        )
        popularity = {row.product_id: min(float(row.events) / 20, 1.0) for row in recent}
        sales = await self._service_json(f"{settings.order_service_url.rstrip('/')}/internal/recommendations/trending?limit=100")
        for rank, sale in enumerate(sales.get("items", [])):
            try:
                popularity[UUID(sale["product_id"])] = max(popularity.get(UUID(sale["product_id"]), 0.0), 1.0 / (rank + 1))
            except (KeyError, ValueError, TypeError):
                continue
        weights = config["weights"]
        available = set(await self.db.scalars(select(Product.id).where(Product.stock_quantity > 0, Product.is_active.is_(True), Product.is_published.is_(True))))
        ranked = [product_id for product_id in ids if product_id in available and product_id not in seed_weights]
        ranked.sort(key=lambda product_id: (
            weights["content"] * scores.get(product_id, 0)
            + weights["behavior"] * behavioral.get(product_id, 0.0)
            + weights["popularity"] * popularity.get(product_id, 0),
            str(product_id),
        ), reverse=True)
        ranked = ranked[:limit]
        items_by_id = {product.id: product for product in await self._product_map(set(ranked), limit=limit)}
        items = [items_by_id[product_id] for product_id in ranked if product_id in items_by_id]
        if not items:
            items = await self.trending(limit)
        result = [ProductResponse.model_validate(p).model_dump(mode="json") for p in items]
        await self._store(cache_key, result)
        return {"items": [ProductResponse.model_validate(p) for p in result], "personalized": bool(seed_weights), "disabled": False}

    async def similar(self, product_id: UUID, limit: int = 6) -> list[Product]:
        if not (await self.config())["sections"].get("similar", True):
            return []
        key = f"rec:v1:similar:{product_id}:{limit}"
        cached = await self._cached(key)
        if cached is not None:
            return [ProductResponse.model_validate(p) for p in cached]
        ids, matrix = await self._vector_model()
        source = await self.db.get(Product, product_id)
        if source is None or not source.is_active or not source.is_published:
            return []
        ordered_ids: list[UUID] = []
        if matrix is not None and product_id in ids:
            index = ids.index(product_id)
            sims = cosine_similarity(matrix[index], matrix).ravel()
            ordered_ids = [ids[i] for i in np.argsort(sims)[::-1] if ids[i] != product_id]
        if len(ordered_ids) < limit:
            trending = await self.trending(limit + 1)
            ordered_ids.extend(product.id for product in trending if product.id != product_id and product.id not in ordered_ids)
        available = set(await self.db.scalars(select(Product.id).where(Product.id.in_(ordered_ids), Product.stock_quantity > 0, Product.is_active.is_(True), Product.is_published.is_(True)))) if ordered_ids else set()
        ordered_ids = [candidate_id for candidate_id in ordered_ids if candidate_id in available]
        candidates = await self._product_map(set(ordered_ids), limit=len(ordered_ids))
        by_id = {product.id: product for product in candidates}
        result_products = [by_id[product_id] for product_id in ordered_ids if product_id in by_id][:limit]
        cached_value = [ProductResponse.model_validate(p).model_dump(mode="json") for p in result_products]
        await self._store(key, cached_value)
        return result_products

    async def frequently_bought(self, product_id: UUID, limit: int = 4) -> list[dict[str, Any]]:
        if not (await self.config())["sections"].get("frequently_bought", True):
            return []
        key = f"rec:v1:fbt:{product_id}:{limit}"
        cached = await self._cached(key)
        if cached is not None:
            return cached
        value = await self._service_json(f"{settings.order_service_url.rstrip('/')}/internal/recommendations/product/{product_id}/frequently-bought-together?limit={limit}")
        counts: dict[UUID, int] = {}
        for item in value.get("items", []):
            try:
                counts[UUID(item["product_id"])] = int(item["orders"])
            except (KeyError, ValueError, TypeError):
                continue
        products = await self._product_map(set(counts), limit=limit)
        products.sort(key=lambda product: counts[product.id], reverse=True)
        items = [{"product": ProductResponse.model_validate(p), "orders": counts[p.id]} for p in products]
        await self._store(key, [{"product": ProductResponse.model_validate(i["product"]).model_dump(mode="json"), "orders": i["orders"]} for i in items])
        return items

    async def recently_viewed(self, user_id: UUID, limit: int = 12) -> list[Product]:
        if not (await self.config())["sections"].get("recently_viewed", True):
            return []
        rows = await self.db.execute(
            select(ProductInteraction.product_id, func.max(ProductInteraction.created_at).label("last_seen"))
            .where(ProductInteraction.user_id == user_id, ProductInteraction.event_type == "view")
            .group_by(ProductInteraction.product_id)
            .order_by(func.max(ProductInteraction.created_at).desc()).limit(limit)
        )
        ranked = [row.product_id for row in rows]
        products = await self._product_map(set(ranked), limit=limit, available_only=False)
        by_id = {p.id: p for p in products}
        return [by_id[product_id] for product_id in ranked if product_id in by_id]

    async def admin_stats(self) -> dict[str, Any]:
        since = datetime.now(UTC) - timedelta(days=30)
        totals = await self.db.execute(
            select(ProductInteraction.event_type, func.count())
            .where(ProductInteraction.created_at >= since)
            .group_by(ProductInteraction.event_type)
        )
        counts = {name: int(count) for name, count in totals}
        trending_rows = await self.db.execute(
            select(ProductInteraction.product_id, func.count().label("activity"))
            .where(ProductInteraction.created_at >= since)
            .group_by(ProductInteraction.product_id)
            .order_by(func.count().desc()).limit(20)
        )
        ranked = [(row.product_id, int(row.activity)) for row in trending_rows]
        if not ranked:
            sales = await self._service_json(f"{settings.order_service_url.rstrip('/')}/internal/recommendations/trending?limit=20")
            ranked = [(UUID(item["product_id"]), int(item["quantity"])) for item in sales.get("items", []) if item.get("product_id")]
        products = await self._product_map({item_id for item_id, _ in ranked}, limit=20, available_only=False)
        by_id = {p.id: p for p in products}
        pairs = await self.db.execute(
            select(ProductInteraction.user_id, ProductInteraction.product_id, func.max(ProductInteraction.created_at).label("clicked_at"))
            .where(ProductInteraction.event_type == "click", ProductInteraction.user_id.is_not(None), ProductInteraction.created_at >= since)
            .group_by(ProductInteraction.user_id, ProductInteraction.product_id).limit(500)
        )
        pair_data = [{"user_id": str(row.user_id), "product_id": str(row.product_id), "clicked_at": row.clicked_at.isoformat()} for row in pairs]
        conversions = 0
        partial = False
        if pair_data:
            try:
                async with ResilientClient(dependency="order-service", timeout=httpx.Timeout(3, connect=1)) as client:
                    response = await client.post(f"{settings.order_service_url.rstrip('/')}/internal/recommendations/conversions", headers={"X-Service-Token": settings.product_to_order_token or settings.internal_service_token}, json={"pairs": pair_data})
                if response.status_code == 200:
                    conversions = int(response.json().get("conversions", 0))
                else:
                    partial = True
            except (httpx.HTTPError, ValueError):
                partial = True
        return {
            "period_days": 30,
            "impressions": counts.get("impression", 0),
            "clicks": counts.get("click", 0),
            "conversions": conversions,
            "partial": partial,
            "trending_products": [{"product": ProductResponse.model_validate(by_id[item_id]), "activity": score} for item_id, score in ranked if item_id in by_id],
            "config": await self.config(),
        }
