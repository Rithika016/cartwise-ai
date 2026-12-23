from locust import HttpUser, between, task


class CartWiseUser(HttpUser):
    wait_time = between(0.5, 1.5)

    @task(3)
    def search_laptops(self) -> None:
        self.client.post(
            "/api/v1/products/search",
            json={
                "query": "laptop 16GB RAM",
                "mode": "hybrid",
                "filters": {"category": "Laptops", "max_price_inr": 70000, "min_ram_gb": 16},
            },
        )

    @task(1)
    def healthz(self) -> None:
        self.client.get("/healthz")
