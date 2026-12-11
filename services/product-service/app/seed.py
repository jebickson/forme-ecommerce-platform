import asyncio
import os
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import AsyncSessionLocal, engine
from app.models import Category, Product

DEFAULT_IMAGE_BASE_URL = os.getenv(
    "SEED_IMAGE_BASE_URL",
    "http://localhost:3000/product-images",
)


@dataclass(frozen=True, slots=True)
class CategorySeed:
    name: str
    description: str
    image: str


@dataclass(frozen=True, slots=True)
class ProductSeed:
    sku: str
    category: str
    name: str
    description: str
    price: Decimal
    stock_quantity: int


CATEGORIES = (
    CategorySeed(
        "Furniture",
        "Considered pieces in honest materials, made to bring comfort and character home.",
        "furniture.jpg",
    ),
    CategorySeed(
        "Lighting",
        "Soft, thoughtful light for slower mornings and warmer evenings.",
        "lighting.jpg",
    ),
    CategorySeed(
        "Home Decor",
        "Small details, natural textures, and objects that make a space your own.",
        "home-decor.jpg",
    ),
    CategorySeed(
        "Kitchenware",
        "Everyday tools and table pieces made for gathering, cooking, and sharing.",
        "kitchenware.jpg",
    ),
    CategorySeed(
        "Accessories",
        "Useful companions for daily routines, weekend plans, and the journeys between.",
        "accessories.jpg",
    ),
    CategorySeed(
        "Stationery",
        "Paper goods for clear thinking, good ideas, and notes worth keeping.",
        "stationery.jpg",
    ),
)

PRODUCTS = (
    ProductSeed(
        "FRN-001", "Furniture", "Nila Oak Lounge Chair",
        "A low, solid-oak lounge chair with a gently curved back and a natural oil finish.",
        Decimal("12499.00"), 11,
    ),
    ProductSeed(
        "FRN-002", "Furniture", "Arlo Two-Seat Sofa",
        "A compact two-seat sofa with a softly textured, removable cotton-blend cover.",
        Decimal("38900.00"), 4,
    ),
    ProductSeed(
        "FRN-003", "Furniture", "Mira Round Side Table",
        "A sturdy round side table in warm mango wood, sized for a favourite book and a cup.",
        Decimal("8250.00"), 8,
    ),
    ProductSeed(
        "FRN-004", "Furniture", "Kora Upholstered Dining Chair",
        "A supportive dining chair with a solid beech frame and a durable woven seat.",
        Decimal("7490.00"), 14,
    ),
    ProductSeed(
        "FRN-005", "Furniture", "Eden Cane Accent Bench",
        "A versatile entryway bench pairing a smooth ash frame with hand-woven cane.",
        Decimal("15600.00"), 6,
    ),
    ProductSeed(
        "FRN-006", "Furniture", "Taro Writing Desk",
        "A clean-lined writing desk with a generous worktop, rounded edges, and two drawers.",
        Decimal("18750.00"), 5,
    ),
    ProductSeed(
        "LGT-001", "Lighting", "Aster Opal Table Lamp",
        "A softly diffused opal-glass globe on a weighted brushed-brass base.",
        Decimal("4250.00"), 18,
    ),
    ProductSeed(
        "LGT-002", "Lighting", "Solis Linen Pendant",
        "A gently tapered linen shade that casts a warm, even glow over a dining table.",
        Decimal("6800.00"), 9,
    ),
    ProductSeed(
        "LGT-003", "Lighting", "Noor Brass Reading Lamp",
        "An adjustable task lamp with a quiet brass finish and a focused, easy-on-the-eyes beam.",
        Decimal("5490.00"), 7,
    ),
    ProductSeed(
        "LGT-004", "Lighting", "Halo Ceramic Bedside Lamp",
        "A hand-finished ceramic base and cotton shade made for a softer bedside light.",
        Decimal("3850.00"), 12,
    ),
    ProductSeed(
        "LGT-005", "Lighting", "Cove Rattan Pendant",
        "A woven rattan pendant that brings natural texture and patterned light to a room.",
        Decimal("7250.00"), 5,
    ),
    ProductSeed(
        "LGT-006", "Lighting", "Luma Sculptural Floor Lamp",
        "A slim floor lamp with a curved stem, stable weighted base, and linen drum shade.",
        Decimal("12900.00"), 3,
    ),
    ProductSeed(
        "DEC-001", "Home Decor", "Amara Ceramic Bud Vase",
        "A petite matte-glazed vase for a single stem, fresh cutting, or a quiet shelf.",
        Decimal("1250.00"), 24,
    ),
    ProductSeed(
        "DEC-002", "Home Decor", "Sora Stoneware Table Vase",
        "A softly textured stoneware vase with a rounded profile and a neutral satin glaze.",
        Decimal("2100.00"), 16,
    ),
    ProductSeed(
        "DEC-003", "Home Decor", "Tierra Textured Planter",
        "A durable indoor planter with a tactile finish and a removable drainage tray.",
        Decimal("1890.00"), 13,
    ),
    ProductSeed(
        "DEC-004", "Home Decor", "Mira Woven Cushion Cover",
        "A breathable cotton cushion cover with a subtle woven pattern and concealed zip.",
        Decimal("1650.00"), 20,
    ),
    ProductSeed(
        "DEC-005", "Home Decor", "Solstice Arch Art Print",
        "A calming, archival-quality art print on heavyweight uncoated paper.",
        Decimal("2450.00"), 10,
    ),
    ProductSeed(
        "DEC-006", "Home Decor", "Pebble Stoneware Catchall",
        "A small hand-finished bowl for keys, jewellery, and everyday pocket finds.",
        Decimal("1450.00"), 19,
    ),
    ProductSeed(
        "KIT-001", "Kitchenware", "Rowan Stoneware Dinner Set",
        "A four-piece place setting with a dinner plate, side plate, bowl, and mug.",
        Decimal("4990.00"), 8,
    ),
    ProductSeed(
        "KIT-002", "Kitchenware", "Kavi Brass Coffee Dripper",
        "A reusable pour-over dripper with a fine mesh filter and a warm brass finish.",
        Decimal("2350.00"), 15,
    ),
    ProductSeed(
        "KIT-003", "Kitchenware", "Onyx Acacia Serving Board",
        "A responsibly sourced acacia board with a generous handle and food-safe finish.",
        Decimal("1750.00"), 17,
    ),
    ProductSeed(
        "KIT-004", "Kitchenware", "Terra Ceramic Mug Pair",
        "Two comfortable, kiln-fired stoneware mugs with a speckled reactive glaze.",
        Decimal("1290.00"), 22,
    ),
    ProductSeed(
        "KIT-005", "Kitchenware", "Leni Linen Table Runner",
        "A washed-linen runner with a relaxed drape, finished edges, and easy-care weave.",
        Decimal("1490.00"), 12,
    ),
    ProductSeed(
        "KIT-006", "Kitchenware", "Arlo Cast-Iron Saucepan",
        "A compact enameled cast-iron saucepan designed for slow sauces and everyday sides.",
        Decimal("3850.00"), 6,
    ),
    ProductSeed(
        "ACC-001", "Accessories", "Nami Everyday Tote",
        "A structured everyday tote in durable cotton canvas with an inside slip pocket.",
        Decimal("1890.00"), 21,
    ),
    ProductSeed(
        "ACC-002", "Accessories", "Cove Canvas Market Bag",
        "A roomy, foldable market bag with reinforced handles and a natural cotton feel.",
        Decimal("990.00"), 28,
    ),
    ProductSeed(
        "ACC-003", "Accessories", "Alba Minimal Wristwatch",
        "A clean analogue watch with a slim case, quiet dial, and interchangeable strap.",
        Decimal("8990.00"), 5,
    ),
    ProductSeed(
        "ACC-004", "Accessories", "Orin Travel Pouch",
        "A padded zip pouch with a water-resistant lining for small essentials on the move.",
        Decimal("1250.00"), 16,
    ),
    ProductSeed(
        "ACC-005", "Accessories", "Ciela Compact Umbrella",
        "A lightweight folding umbrella with a wind-resistant frame and a recycled-fabric canopy.",
        Decimal("1490.00"), 9,
    ),
    ProductSeed(
        "ACC-006", "Accessories", "Arlo Leather Card Case",
        "A slim, responsibly sourced leather card case with four pockets and a soft edge finish.",
        Decimal("2100.00"), 7,
    ),
    ProductSeed(
        "STA-001", "Stationery", "Sora Linen Journal",
        "A lay-flat, thread-bound journal with a tactile linen cover and 160 ruled pages.",
        Decimal("890.00"), 30,
    ),
    ProductSeed(
        "STA-002", "Stationery", "Kumo Dot Grid Notebook Set",
        "A pair of soft-cover dot-grid notebooks with smooth, fountain-pen-friendly paper.",
        Decimal("640.00"), 26,
    ),
    ProductSeed(
        "STA-003", "Stationery", "Cedar Weekly Planner",
        "An undated weekly planner with room for priorities, notes, and small plans.",
        Decimal("1150.00"), 18,
    ),
    ProductSeed(
        "STA-004", "Stationery", "Studio No. 04 Sketchbook",
        "A sturdy A5 sketchbook with heavyweight blank pages for drawing and studies.",
        Decimal("780.00"), 14,
    ),
    ProductSeed(
        "STA-005", "Stationery", "Forme Brass Bookmark",
        "A slim solid-brass bookmark that develops a warm patina with everyday use.",
        Decimal("450.00"), 32,
    ),
    ProductSeed(
        "STA-006", "Stationery", "Field Notes Desk Pad",
        "A tear-off desk pad with a weekly overview, recycled paper, and a sturdy backing.",
        Decimal("520.00"), 25,
    ),
)


async def seed_catalog(
    session: AsyncSession,
    image_base_url: str = DEFAULT_IMAGE_BASE_URL,
) -> tuple[int, int]:
    categories = {
        category.name: category
        for category in (
            await session.scalars(
                select(Category).where(
                    Category.name.in_([item.name for item in CATEGORIES])
                )
            )
        ).all()
    }
    categories_created = 0
    for seed in CATEGORIES:
        if seed.name not in categories:
            category = Category(name=seed.name, description=seed.description,
                                image_url=f"{image_base_url.rstrip('/')}/{seed.image}")
            session.add(category)
            categories[seed.name] = category
            categories_created += 1
    await session.flush()

    skus = [product.sku for product in PRODUCTS]
    existing_skus = set(
        (
            await session.scalars(
                select(Product.sku).where(Product.sku.in_(skus))
            )
        ).all()
    )
    products_created = 0
    image_base_url = image_base_url.rstrip("/")
    category_images = {category.name: category.image for category in CATEGORIES}
    for seed in PRODUCTS:
        if seed.sku in existing_skus:
            continue
        session.add(
            Product(
                category_id=categories[seed.category].id,
                name=seed.name,
                description=seed.description,
                sku=seed.sku,
                price=seed.price,
                stock_quantity=seed.stock_quantity,
                image_urls=[
                    f"{image_base_url}/{category_images[seed.category]}"
                ],
            )
        )
        products_created += 1

    await session.flush()
    return categories_created, products_created


async def main() -> None:
    try:
        async with AsyncSessionLocal() as session:
            async with session.begin():
                categories_created, products_created = await seed_catalog(session)
        print(
            "Catalog seed complete: "
            f"{categories_created} categories created, "
            f"{products_created} products created."
        )
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
