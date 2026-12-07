from uuid import uuid4


async def test_wishlist_is_unique_private_and_persists_after_login(client):
    password = "SecurePass1"

    async def login(email):
        response = await client.post("/auth/login", data={"username": email, "password": password})
        assert response.status_code == 200
        return {"Authorization": f"Bearer {response.json()['access_token']}"}

    async def create(email):
        response = await client.post("/auth/register", json={
            "email": email, "first_name": "Test", "last_name": "Shopper", "password": password,
        })
        assert response.status_code == 201
        return await login(email)

    email = f"{uuid4()}@example.com"
    owner = await create(email)
    other = await create(f"{uuid4()}@example.com")
    product = str(uuid4())
    path = f"/wishlist/{product}"

    assert (await client.get("/wishlist")).status_code == 401
    assert (await client.put(path, headers=owner)).status_code == 204
    assert (await client.put(path, headers=owner)).status_code == 204
    assert (await client.get("/wishlist/count", headers=owner)).json() == {"count": 1}
    assert (await client.delete(path, headers=other)).status_code == 204
    assert (await client.get("/wishlist", headers=other)).json() == []
    new_session = await login(email)
    assert (await client.get("/wishlist", headers=new_session)).json() == [product]
    assert (await client.delete(path, headers=new_session)).status_code == 204
    assert (await client.get("/wishlist/count", headers=owner)).json() == {"count": 0}
