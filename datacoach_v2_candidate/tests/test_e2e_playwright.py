"""Test E2E Playwright (optionnel : ignoré proprement si Playwright n'est pas installé).

Installation éventuelle :
    pip install playwright
    playwright install chromium
Puis lancer avec le serveur local actif :
    DATACOACH_E2E_URL=http://127.0.0.1:8000 python -m unittest tests.test_e2e_playwright -v
"""

import importlib.util
import os
import unittest

HAS_PLAYWRIGHT = importlib.util.find_spec("playwright") is not None


@unittest.skipUnless(HAS_PLAYWRIGHT, "Playwright non installé (pip install playwright).")
class WorkspacePlaywrightTests(unittest.TestCase):
    def test_workspace_loads_and_navigates_stitch_views(self):
        from playwright.sync_api import sync_playwright

        url = os.getenv("DATACOACH_E2E_URL", "http://127.0.0.1:8000/workspace")
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page()
            page.goto(url, wait_until="networkidle")
            self.assertIn("Data Cleaner AI", page.title())
            page.click('button[data-nav="agent"]')
            self.assertTrue(page.locator("#st-view-agent").is_visible())
            page.click("#theme-button")
            self.assertEqual(page.locator("#dc-v3").get_attribute("data-theme"), "dark")
            browser.close()
