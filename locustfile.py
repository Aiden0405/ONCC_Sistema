from locust import HttpUser, task, between

class ONCCPerformanceTest(HttpUser):
    wait_time = between(1, 3)

    @task
    def test_home_page(self):
        self.client.get("/")