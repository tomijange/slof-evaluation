#!/usr/bin/python

# Copyright The OpenTelemetry Authors
# SPDX-License-Identifier: Apache-2.0

"""
The users of the OpenTelemetry Demo's load generator, from src/load-generator/locustfile.py of the demo 3.1.0

OtelDemoUser sends the HTTP requests of the demo's WebsiteUser, with the same tasks and weights. It starts a task every
1 to 10 seconds, as the demo's think time of 1 to 10 seconds, but open-loop with pacing.paced: a slow shop does not
get fewer requests. The browser users keep the demo's think time after each task.
OtelDemoBrowserUser drives headless Chromium through the shop like the demo's WebsiteBrowserUser, so the frontend also
serves page loads, static files, images and the browser's own telemetry, as for a real visitor.

Left out on purpose, as each would change what the SLO responses measure:

- OpenTelemetry tracing, logs and metrics of the load generator. They would be exported to the SUE's collector and add
  to the SUE's CPU and energy.
- ask_agent. It calls the agent service directly, past frontend-proxy, so the frontend never sees these requests, and
  the short name `agent` does not resolve from the load generator's namespace.
- flood_home. It asks flagd for a flag on every run of the task, which adds requests to the SUE even when the flag is
  off, as it is by default.

The browser user needs the image in images/locust-browser, which has locust-plugins, Playwright and Chromium.
"""

import json
import os
import random
import uuid

from locust import HttpUser, between, task
from locust_plugins.users.playwright import PageWithRetry, PlaywrightUser, event, pw
from pacing import paced

BROWSER_USERS = 10
"""Users that drive a browser, out of the spec's max_users. Each runs its own Chromium, so they cost far more CPU and
memory in the load generator than HTTP users"""

categories = [
    "binoculars",
    "telescopes",
    "accessories",
    "assembly",
    "travel",
    "books",
    None,
]

products = [
    "0PUK6V6EV0",
    "1YMWWN1N4O",
    "2ZYFJ3GM2N",
    "66VCHSJNUP",
    "6E92ZMYYFZ",
    "9SIQT8TOJO",
    "L9ECAV7KIM",
    "LS4PSXUNUM",
    "OLJCESPC7Z",
    "HQTGWGPNH4",
]

with open(os.path.join(os.path.dirname(__file__), "people.json")) as people_file:
    people = json.load(people_file)


class OtelDemoUser(HttpUser):
    wait_time = paced(1, 10)

    @task(1)
    def index(self):
        self.client.get("/")

    @task(10)
    def browse_product(self):
        self.client.get("/api/products/" + random.choice(products))

    @task(3)
    def get_recommendations(self):
        params = {
            "productIds": [random.choice(products)],
        }
        self.client.get("/api/recommendations", params=params)

    @task(3)
    def get_ads(self):
        params = {
            "contextKeys": [random.choice(categories)],
        }
        self.client.get("/api/data/", params=params)

    @task(3)
    def view_cart(self):
        self.client.get("/api/cart")

    @task(2)
    def add_to_cart(self, user=""):
        if user == "":
            user = str(uuid.uuid1())
        product = random.choice(products)
        self.client.get("/api/products/" + product)
        cart_item = {
            "item": {
                "productId": product,
                "quantity": random.choice([1, 2, 3, 4, 5, 10]),
            },
            "userId": user,
        }
        self.client.post("/api/cart", json=cart_item)

    @task(1)
    def checkout(self):
        # checkout call with an item added to cart
        user = str(uuid.uuid1())
        self.add_to_cart(user=user)
        self.client.post("/api/checkout", json={**random.choice(people), "userId": user})

    @task(1)
    def checkout_multi(self):
        # checkout call which adds 2-4 different items to cart before checkout
        user = str(uuid.uuid1())
        for _ in range(random.choice([2, 3, 4])):
            self.add_to_cart(user=user)
        self.client.post("/api/checkout", json={**random.choice(people), "userId": user})

    def on_start(self):
        self.index()


class OtelDemoBrowserUser(PlaywrightUser):
    """
    A visitor in headless Chromium, with the tasks of the demo's WebsiteBrowserUser

    Each task is one Locust request with method BROWSER, from the first navigation until the page shows the result, so
    the users' SLO responses can leave them out with method!="BROWSER". A step that fails, for example because an
    element does not appear within its timeout, counts as a failed request. The demo's version only logged such errors.
    """

    fixed_count = BROWSER_USERS
    wait_time = between(1, 10)
    headless = True
    log_tasks = False
    """The tasks report themselves with event(), so locust-plugins does not add a TASK request for each"""
    error_screenshot_made = True
    """Turns off locust-plugins' screenshot of the first error, which it would write into the read-only /home/locust"""

    @task
    @pw
    async def change_currency(self, page: PageWithRetry):
        async with event(self, "browser: change currency on cart", request_type="BROWSER"):
            await page.goto("/cart", wait_until="domcontentloaded")
            await page.select_option('[name="currency_code"]', "CHF")
        # gives the browser time to export its spans before the page closes, as in the demo
        await page.wait_for_timeout(2000)

    @task
    @pw
    async def add_product_to_cart(self, page: PageWithRetry):
        async with event(self, "browser: add product to cart", request_type="BROWSER"):
            # waits until the image of the Roof Binoculars loaded, so the home page is usable
            async with page.expect_event(
                "response",
                predicate=lambda r: "/images/products/RoofBinoculars.jpg" in r.url and r.status == 200,
                timeout=15000,
            ):
                await page.goto("/", wait_until="domcontentloaded")
            await page.click('p:has-text("Roof Binoculars")')
            await page.wait_for_load_state("domcontentloaded")
            await page.click('button:has-text("Add To Cart")')
            await page.wait_for_load_state("domcontentloaded")
        await page.wait_for_timeout(2000)
