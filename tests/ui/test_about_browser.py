"""Read-only browser verification through the running iii HTTP edge."""
import os

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect

from diagram_assets import DIAGRAM_PATHS


@pytest.mark.browser
@pytest.mark.parametrize("width,height", [(1440, 1000), (390, 844), (320, 800)])
def test_about_responsive_diagrams(page, tmp_path, width, height):
    base = os.environ.get("TASKFLOW_BASE_URL", "http://localhost:3111").rstrip("/")
    page.set_viewport_size({"width": width, "height": height})
    console_errors, page_errors, failed_requests, images = [], [], [], {}
    page.on("console", lambda message: console_errors.append(message.text) if message.type == "error" else None)
    page.on("pageerror", lambda error: page_errors.append(str(error)))
    page.on("requestfailed", lambda request: failed_requests.append((request.url, request.failure)))
    page.on("response", lambda response: images.update({response.url: response}) if response.url in {
        base + path for path in DIAGRAM_PATHS.values()
    } else None)
    page.add_init_script("""
        window.cspViolations = [];
        document.addEventListener('securitypolicyviolation', event => {
            window.cspViolations.push(event.violatedDirective);
        });
    """)

    response = page.goto(base + "/about", wait_until="load")
    assert response.status == 200
    assert "img-src 'self';" in response.headers["content-security-policy"]
    figures = page.locator("article figure")
    expect(figures).to_have_count(4)
    expect(page.locator("article figure figcaption a")).to_have_count(4)
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    sizes = figures.locator("img").evaluate_all("""
        images => images.map(img => ({
            path: img.getAttribute('src'),
            complete: img.complete,
            naturalWidth: img.naturalWidth,
            naturalHeight: img.naturalHeight,
            width: img.getBoundingClientRect().width,
            height: img.getBoundingClientRect().height,
            left: img.getBoundingClientRect().left,
            right: img.getBoundingClientRect().right
        }))
    """)
    assert [size["path"] for size in sizes] == list(DIAGRAM_PATHS.values())
    for size in sizes:
        image = images[base + size["path"]]
        assert image.status == 200
        assert image.headers["content-type"] == "image/png"
        assert image.headers["x-content-type-options"] == "nosniff"
        assert size["complete"] and size["naturalWidth"] > 0 and size["naturalHeight"] > 0
        assert 0 <= size["left"] < size["right"] <= width
        assert abs(size["width"] * size["naturalHeight"] / size["naturalWidth"] - size["height"]) < 1
    assert not page.evaluate("window.cspViolations")
    assert not page_errors
    assert not [failure for failure in failed_requests if failure[0].startswith(base + "/")]
    print(f"{width}x{height}: all four diagrams decoded and fit the viewport; console errors={console_errors}; failed requests={failed_requests}")
    page.screenshot(path=tmp_path / f"about-{width}.png", full_page=True)
    # The full-size link is a same-origin image document, usable for native zoom.
    figures.first.locator("figcaption a").click()
    expect(page).to_have_url(base + DIAGRAM_PATHS["architecture"])
    assert page.locator("img").evaluate("img => img.complete && img.naturalWidth === 3502")
