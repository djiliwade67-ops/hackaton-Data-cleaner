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
            # Keep the desktop navigation visible regardless of the host's
            # default Playwright viewport or device scale configuration.
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.goto(url, wait_until="networkidle")
            self.assertIn("Data Cleaner AI", page.title())
            # The local server deliberately starts behind the sign-in screen.
            # Use its loopback-only development session before testing navigation.
            page.locator("#retry-session").click()
            page.wait_for_function(
                "document.querySelector('#dc-v3')?.dataset.auth === 'in'",
                timeout=10_000,
            )
            page.click('button[data-nav="agent"]')
            self.assertTrue(page.locator("#st-view-agent").is_visible())
            page.click("#theme-button")
            self.assertEqual(page.locator("#dc-v3").get_attribute("data-theme"), "dark")
            browser.close()

    def test_pyodide_worker_accepts_dictionary_kpis(self):
        from playwright.sync_api import sync_playwright

        url = os.getenv("DATACOACH_E2E_URL", "http://127.0.0.1:8000/workspace")
        code = "\n".join([
            "counts = df['category'].value_counts()",
            "kpis = {'total_observations': int(len(df)), 'distinct_categories': int(df['category'].nunique())}",
            "result = {'counts': counts.to_dict()}",
        ])
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page()
            page.goto(url, wait_until="domcontentloaded")
            result = page.evaluate("""async (code) => {
              const { PyodideRunner } = await import('/frontend/execution/pyodide_runner.js');
              const runner = new PyodideRunner();
              try {
                return await runner.run({
                  ref: { project_id: 'e2e', dataset_id: 'tiny', version_id: 'v1' },
                  code,
                  csvText: 'category\\nA\\nB\\nA\\n',
                });
              } finally { runner.close(); }
            }""", code)
            browser.close()

        self.assertEqual(result["status"], "succeeded", result.get("error"))
        self.assertEqual(result["results"]["counts"], {"A": 2, "B": 1})
        self.assertEqual(result["kpis"], [
            {"label": "total observations", "value": 3},
            {"label": "distinct categories", "value": 2},
        ])
