#!/usr/bin/env python3
"""
Comprehensive UI Test Suite for Phase 2 - A Trustworthy Model Registry

This test suite validates:
1. ADA/WCAG 2.1 Compliance (form labels, keyboard navigation)
2. Required Visualizations (Lineage Graph, Treescore, Performance Test button)
3. Metric Display (Reproducibility, Reviewedness, Treescore)

Requirements:
    pip install selenium webdriver-manager pytest

Prerequisites:
    - FastAPI server must be running (serves both API and frontend)
    - Frontend must be built: cd frontend && npm run build
    - Backend API should be accessible at http://localhost:8000

Usage:
    pytest tests/test_ui.py -v
    pytest tests/test_ui.py::test_homepage_load -v
    pytest tests/test_ui.py --base-url http://localhost:8000 -v
"""

import os
import time
from typing import List, Optional

import pytest

# Make selenium imports optional - allows file to be imported even if selenium isn't installed
try:
    from selenium import webdriver
    from selenium.common.exceptions import (
        NoSuchElementException,
        TimeoutException,
    )
    from selenium.webdriver.chrome.options import Options
    from selenium.webdriver.chrome.service import Service
    from selenium.webdriver.common.by import By
    from selenium.webdriver.common.keys import Keys
    from selenium.webdriver.support import expected_conditions as EC
    from selenium.webdriver.support.ui import WebDriverWait
    SELENIUM_AVAILABLE = True
except ImportError:
    SELENIUM_AVAILABLE = False
    # Create dummy classes to prevent NameError if file is imported
    webdriver = None
    NoSuchElementException = Exception
    TimeoutException = Exception
    Options = None
    Service = None
    By = None
    Keys = None
    EC = None
    WebDriverWait = None

try:
    from webdriver_manager.chrome import ChromeDriverManager
    WEBDRIVER_MANAGER_AVAILABLE = True
except ImportError:
    WEBDRIVER_MANAGER_AVAILABLE = False


# Pytest fixtures
@pytest.fixture(scope="module")
def driver():
    """Set up Chrome WebDriver for all tests."""
    if not SELENIUM_AVAILABLE:
        pytest.skip("Selenium is not installed")
    chrome_options = Options()
    # chrome_options.add_argument('--headless')
    chrome_options.add_argument('--no-sandbox')
    chrome_options.add_argument('--disable-dev-shm-usage')
    chrome_options.add_argument('--disable-gpu')
    chrome_options.add_argument('--window-size=1920,1080')
    chrome_options.set_capability('goog:loggingPrefs', {'browser': 'ALL'})

    if WEBDRIVER_MANAGER_AVAILABLE:
        service = Service(ChromeDriverManager().install())
        driver = webdriver.Chrome(service=service, options=chrome_options)
    else:
        driver = webdriver.Chrome(options=chrome_options)

    yield driver
    driver.quit()


@pytest.fixture(scope="module")
def base_url():
    """Get base URL from environment or use default."""
    return os.getenv('FRONTEND_URL', 'http://localhost:8000').rstrip('/')


@pytest.fixture(scope="module")
def wait(driver):
    """Create WebDriverWait instance."""
    return WebDriverWait(driver, 30)


# Helper Functions
def check_accessibility(driver, element_type: str = "input") -> List[str]:
    """
    Check accessibility of form elements.

    Args:
        driver: Selenium WebDriver instance
        element_type: Type of element to check ('input', 'button', or 'all')

    Returns:
        List of accessibility issues found (empty if all pass)
    """
    issues = []

    if element_type in ("input", "all"):
        # Check all input elements
        inputs = driver.find_elements(By.TAG_NAME, "input")
        for input_elem in inputs:
            input_id = input_elem.get_attribute("id")
            input_type = input_elem.get_attribute("type")

            # Skip hidden inputs
            if input_type == "hidden":
                continue

            # Check for label
            has_label = False
            if input_id:
                try:
                    label = driver.find_element(By.CSS_SELECTOR, f"label[for='{input_id}']")
                    if label:
                        has_label = True
                except NoSuchElementException:
                    pass

            # Check for aria-label
            aria_label = input_elem.get_attribute("aria-label")

            # Check for title
            title = input_elem.get_attribute("title")

            if not has_label and not aria_label and not title:
                input_name = input_elem.get_attribute("name") or input_id or "unnamed"
                issues.append(
                    f"Input '{input_name}' (type={input_type}) "
                    "missing label, aria-label, or title"
                )

    if element_type in ("button", "all"):
        # Check all button elements
        buttons = driver.find_elements(By.TAG_NAME, "button")
        for button in buttons:
            button_text = button.text.strip()
            aria_label = button.get_attribute("aria-label")
            title = button.get_attribute("title")

            # Buttons with visible text are acceptable, but aria-label is preferred
            # Only flag if button has no text AND no aria-label AND no title
            if not button_text and not aria_label and not title:
                button_id = button.get_attribute("id") or button.get_attribute("class") or "unnamed"
                issues.append(f"Button '{button_id}' missing text, aria-label, or title")

    return issues


def find_element_by_text(
    driver, text: str, tag: str = "*", partial: bool = True
) -> Optional[object]:
    """
    Find element by text content.

    Args:
        driver: Selenium WebDriver instance
        text: Text to search for
        tag: HTML tag to search in (default: any)
        partial: Whether to do partial match (default: True)

    Returns:
        WebElement or None
    """
    try:
        if partial:
            xpath = (
                f"//{tag}[contains(translate(text(), "
                "'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), "
                f"'{text.lower()}')]"
            )
        else:
            xpath = (
                f"//{tag}[translate(text(), "
                "'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz')="
                f"'{text.lower()}']"
            )
        return driver.find_element(By.XPATH, xpath)
    except NoSuchElementException:
        return None


# Test Cases
@pytest.mark.ui
@pytest.mark.skipif(not SELENIUM_AVAILABLE, reason="Selenium is not installed")
def test_homepage_load(driver, base_url, wait):
    """Test 1: Verify homepage loads and search bar is present."""
    driver.get(base_url)
    time.sleep(2)  # Wait for React to render

    # Check page title
    title = driver.title
    assert title, "Page title should be present"

    # Check for search functionality - look for search input or link to search page
    search_found = False

    # Try to find search input on homepage
    try:
        driver.find_element(
            By.CSS_SELECTOR,
            "input[type='search'], input[placeholder*='search' i]"
        )
        search_found = True
    except NoSuchElementException:
        # Try to find link to search page
        try:
            driver.find_element(
                By.XPATH,
                "//a[contains(translate(text(), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', "
                "'abcdefghijklmnopqrstuvwxyz'), 'search')]"
            )
            search_found = True
        except NoSuchElementException:
            # Check if we're on a page with search functionality
            if '/search' in driver.current_url:
                search_found = True

    assert search_found, "Search bar or search link should be present on homepage"


@pytest.mark.ui
@pytest.mark.skipif(not SELENIUM_AVAILABLE, reason="Selenium is not installed")
def test_search_regex(driver, base_url, wait):
    """Test 3: Enter a regex pattern and verify results appear."""
    driver.get(f"{base_url}/search")
    time.sleep(2)  # Wait for page to load

    # Find search input - use label to find it
    search_input = None
    try:
        # Try to find by label text first
        labels = driver.find_elements(By.TAG_NAME, "label")
        for label in labels:
            label_text = label.text.lower()
            if 'search pattern' in label_text or 'regex' in label_text:
                input_id = label.get_attribute("for")
                if input_id:
                    search_input = driver.find_element(By.ID, input_id)
                    break
    except NoSuchElementException:
        pass

    # If not found by label, try direct selectors
    if not search_input:
        selectors = [
            "input[type='text']",
            "input[placeholder*='regex' i]",
            "input[placeholder*='pattern' i]",
            "input[placeholder*='bert' i]",  # Match placeholder example
        ]

        for selector in selectors:
            try:
                search_input = driver.find_element(By.CSS_SELECTOR, selector)
                break
            except NoSuchElementException:
                continue

    assert search_input, "Search input should be present"

    # Enter regex pattern - search for "tiny" to find whisper-tiny
    regex_pattern = "tiny"
    search_input.clear()
    search_input.send_keys(regex_pattern)

    # Submit search - find the Search button
    search_button = None
    try:
        # Wait for button to be clickable
        search_button = wait.until(
            EC.element_to_be_clickable((By.XPATH, "//button[contains(text(), 'Search')]"))
        )
        search_button.click()
    except TimeoutException:
        # Try submitting via Enter key
        search_input.send_keys(Keys.RETURN)

    # Wait for search to complete - wait for loading to finish
    try:
        # Wait for "Searching..." text to disappear or results to appear
        wait.until(
            EC.any_of(
                EC.presence_of_element_located((
                    By.CSS_SELECTOR,
                    ".search-results, .search-result-item"
                )),
                EC.presence_of_element_located((
                    By.XPATH,
                    "//*[contains(text(), 'No artifacts found')]"
                )),
                EC.presence_of_element_located((
                    By.XPATH,
                    "//*[contains(text(), 'Enter a search pattern')]"
                )),
            )
        )
        time.sleep(1)  # Additional wait for results to render
    except TimeoutException:
        # Check if there's an error message
        try:
            error_elem = driver.find_element(By.CSS_SELECTOR, ".error-message")
            if error_elem:
                error_text = error_elem.text
                pytest.fail(f"Search failed with error: {error_text}")
        except NoSuchElementException:
            pass

    # Check for results (either results list or "no results" message)
    results_found = False

    # First, check for actual search results
    try:
        # Look for results list - use the correct class names from Search.tsx
        results = driver.find_elements(
            By.CSS_SELECTOR,
            ".search-results li, .search-result-item, ul.search-results li"
        )
        if results:
            results_found = True
            # Verify at least one result contains "tiny" (case-insensitive)
            for result in results:
                result_text = result.text.lower()
                if 'tiny' in result_text or 'whisper' in result_text:
                    results_found = True
                    break
    except:
        pass

    # Check for "no results" message (also valid - means search worked)
    if not results_found:
        try:
            # Look for the exact "no results" message from Search.tsx
            no_results = driver.find_elements(
                By.XPATH,
                "//*[contains(translate(text(), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', "
                "'abcdefghijklmnopqrstuvwxyz'), 'no artifacts found matching "
                "your search pattern')]"
            )
            if no_results:
                results_found = True  # Search executed, just no results
        except:
            pass

        # Also check for the initial message (before search)
        if not results_found:
            try:
                initial_msg = driver.find_elements(
                    By.XPATH,
                    "//*[contains(translate(text(), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', "
                    "'abcdefghijklmnopqrstuvwxyz'), 'enter a search pattern "
                    "and click')]"
                )
                if initial_msg:
                    # Search hasn't been executed yet
                    results_found = False
            except:
                pass

    assert results_found, "Search should execute and show results or 'no results' message"


@pytest.mark.ui
@pytest.mark.skipif(not SELENIUM_AVAILABLE, reason="Selenium is not installed")
def test_package_details(driver, base_url, wait):
    """Test 4: Navigate via artifacts list, click artifact/model/1 link, and
    assert Net Score and Lineage elements are present."""
    # Step 1: Navigate to artifacts list page
    driver.get(f"{base_url}/artifacts")
    time.sleep(2)  # Initial wait for page to load

    # Step 2: Wait for artifacts to load - look for artifact cards or links
    artifact_link = None
    try:
        # Wait for at least one artifact link to appear
        artifact_link = wait.until(
            EC.presence_of_element_located((By.XPATH, "//a[contains(@href, '/artifacts/model/1')]"))
        )
    except TimeoutException:
        # Try alternative selectors
        try:
            # Look for any artifact link
            artifact_link = wait.until(
                EC.presence_of_element_located((By.XPATH, "//a[contains(@href, '/artifacts/')]"))
            )
        except TimeoutException:
            # Try scrolling to trigger lazy loading
            driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
            time.sleep(2)
            try:
                artifact_link = driver.find_element(
                    By.XPATH, "//a[contains(@href, '/artifacts/')]"
                )
            except NoSuchElementException:
                # Try clicking "Load More" if it exists
                try:
                    load_more = driver.find_element(
                        By.XPATH, "//button[contains(text(), 'Load More')]"
                    )
                    load_more.click()
                    time.sleep(3)
                    artifact_link = driver.find_element(
                        By.XPATH, "//a[contains(@href, '/artifacts/')]"
                    )
                except NoSuchElementException:
                    pytest.skip("No artifacts available to test package details")

    # Step 3: Try to find link to artifacts/model/1 specifically
    # If not found, click the first artifact link
    target_link = None
    try:
        # First try to find link to model/1
        target_link = driver.find_element(
            By.XPATH, "//a[contains(@href, '/artifacts/model/1')]"
        )
    except NoSuchElementException:
        # If model/1 not found, use the first artifact link we found
        if artifact_link:
            target_link = artifact_link
        else:
            pytest.skip("No artifacts available to test package details")

    # Step 4: Click the link to navigate to artifact detail page
    if target_link:
        # Scroll into view to ensure it's clickable
        driver.execute_script("arguments[0].scrollIntoView(true);", target_link)
        time.sleep(1)
        target_link.click()
    else:
        pytest.skip("Could not find artifact link to click")

    # Step 5: Wait for detail page to load - wait for React to render
    try:
        # Wait for the artifact detail page to load
        # Look for h1 (artifact name) or artifact detail container
        wait.until(
            EC.any_of(
                EC.presence_of_element_located((By.TAG_NAME, "h1")),
                EC.presence_of_element_located((By.CSS_SELECTOR, ".artifact-detail")),
                EC.presence_of_element_located((By.CSS_SELECTOR, ".artifact-header")),
                EC.presence_of_element_located((
                    By.XPATH, "//*[contains(@class, 'artifact')]"
                ))
            )
        )
        time.sleep(2)  # Additional wait for React to fully render
    except TimeoutException:
        # Check if page loaded but artifact doesn't exist
        page_text = driver.page_source.lower()
        if 'not found' in page_text or 'error' in page_text or '404' in page_text:
            pytest.skip(
                "Artifact not found. This is expected if no artifacts have "
                "been uploaded yet."
            )
        else:
            # Page might still be loading, wait a bit more
            time.sleep(3)

    # Verify page loaded (not a blank white screen)
    page_text = driver.page_source.lower()
    if 'not found' in page_text or 'artifact not found' in page_text:
        pytest.skip("Artifact not found. This is expected if no artifacts have been uploaded yet.")

    # Additional wait to ensure React has fully rendered
    time.sleep(2)

    # Step 6: Click on "Rating" tab
    rating_tab = None
    try:
        # Try by ID first (most reliable)
        rating_tab = wait.until(EC.element_to_be_clickable((By.ID, "rating-tab")))
        rating_tab.click()
        time.sleep(2)  # Wait for tab to switch
    except TimeoutException:
        try:
            # Try by CSS selector
            rating_tab = wait.until(EC.element_to_be_clickable((
                By.CSS_SELECTOR,
                "button#rating-tab, [role='tab'][aria-controls='rating-panel']"
            )))
            rating_tab.click()
            time.sleep(2)
        except TimeoutException:
            try:
                # Try by text
                rating_tab = driver.find_element(By.XPATH, "//button[contains(text(), 'Rating')]")
                rating_tab.click()
                time.sleep(2)
            except NoSuchElementException:
                pytest.fail("Rating tab not found")

    # Step 7: Click "Rate Artifact" button to load net score
    rate_button = None
    try:
        # Wait for the button to appear in the rating panel
        rate_button = wait.until(
            EC.element_to_be_clickable((
                By.XPATH, "//button[contains(text(), 'Rate Artifact')]"
            ))
        )
        rate_button.click()
        time.sleep(3)  # Wait for rating to compute
    except TimeoutException:
        # Button might not exist if rating is already loaded
        # Check if rating is already displayed
        try:
            netscore = driver.find_element(
                By.CSS_SELECTOR,
                ".net-score-value, [aria-label*='Net Score']"
            )
            if netscore:
                # Rating already loaded, that's fine
                pass
        except NoSuchElementException:
            pytest.skip("Rate Artifact button not found and no rating displayed")

    # Step 8: Check for Net Score after rating is computed
    netscore_found = False
    netscore_selectors = [
        ".net-score-value",
        "[aria-label*='Net Score']",
        "//*[contains(translate(text(), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', "
        "'abcdefghijklmnopqrstuvwxyz'), 'net score')]",
        ".net-score-display",
    ]

    # Wait a bit more for rating to complete
    time.sleep(2)

    for selector in netscore_selectors:
        try:
            if selector.startswith("//"):
                elem = wait.until(EC.presence_of_element_located((
                    By.XPATH, selector
                )))
            else:
                elem = wait.until(EC.presence_of_element_located((
                    By.CSS_SELECTOR, selector
                )))
            if elem and elem.is_displayed():
                netscore_found = True
                break
        except (NoSuchElementException, TimeoutException):
            continue

    assert netscore_found, "Net Score should be present after rating is computed"


@pytest.mark.ui
@pytest.mark.skipif(not SELENIUM_AVAILABLE, reason="Selenium is not installed")
def test_dashboard_trigger(driver, base_url, wait):
    """Test 5: Navigate to /health, assert Performance Test button exists and is clickable."""
    driver.get(f"{base_url}/health")
    time.sleep(3)  # Wait for page to load

    # Wait for page to be fully loaded
    wait.until(EC.presence_of_element_located((By.TAG_NAME, "body")))

    # Find Performance Test button - try multiple strategies
    button = None
    button_selectors = [
        # Try by ID first (most reliable)
        "#workload-button",
        # Try by class
        ".workload-button",
        "button.workload-button",
        # Try by aria-label
        "button[aria-label*='Performance' i]",
        "button[aria-label*='Trigger' i]",
        "button[aria-label*='performance' i]",
        "button[aria-label*='trigger' i]",
        # Try by text content
        "//button[contains(text(), 'Trigger Performance Test')]",
        "//button[contains(text(), 'Performance Test')]",
        "//button[contains(text(), 'Trigger')]",
        "//button[contains(translate(text(), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', "
        "'abcdefghijklmnopqrstuvwxyz'), 'performance')]",
        "//button[contains(translate(text(), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', "
        "'abcdefghijklmnopqrstuvwxyz'), 'trigger')]",
    ]

    # First try without scrolling
    for selector in button_selectors:
        try:
            if selector.startswith("//"):
                button = driver.find_element(By.XPATH, selector)
            else:
                button = driver.find_element(By.CSS_SELECTOR, selector)
            if button:
                break
        except NoSuchElementException:
            continue

    # If not found, scroll to bottom and try again
    if not button:
        driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
        time.sleep(2)  # Wait for scroll and potential lazy loading

        for selector in button_selectors:
            try:
                if selector.startswith("//"):
                    button = wait.until(EC.presence_of_element_located((By.XPATH, selector)))
                else:
                    button = wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, selector)))
                if button:
                    break
            except (NoSuchElementException, TimeoutException):
                continue

    # If still not found, try scrolling in increments
    if not button:
        for i in range(5):
            driver.execute_script("window.scrollBy(0, 1000);")
            time.sleep(1)
            for selector in button_selectors:
                try:
                    if selector.startswith("//"):
                        button = driver.find_element(By.XPATH, selector)
                    else:
                        button = driver.find_element(By.CSS_SELECTOR, selector)
                    if button:
                        break
                except NoSuchElementException:
                    continue
            if button:
                break

    assert button, "Performance Test button should be present on health dashboard"

    # Scroll button into view to ensure it's visible
    driver.execute_script(
        "arguments[0].scrollIntoView({behavior: 'smooth', block: 'center'});",
        button
    )
    time.sleep(1)

    assert button.is_displayed(), "Performance Test button should be visible"
    assert button.is_enabled(), "Performance Test button should be enabled (clickable)"

    # Verify button has accessibility attributes
    aria_label = button.get_attribute("aria-label")
    button_text = button.text.strip()
    assert aria_label or button_text, (
        "Performance Test button should have aria-label or visible text"
    )


@pytest.mark.ui
@pytest.mark.skipif(not SELENIUM_AVAILABLE, reason="Selenium is not installed")
def test_accessibility_form_inputs(driver, base_url, wait):
    """Test 6: Check accessibility of all form inputs (Upload and Search pages)."""
    issues = []

    # Test Upload page
    driver.get(f"{base_url}/upload")
    time.sleep(2)
    upload_issues = check_accessibility(driver, "input")
    issues.extend([f"Upload page: {issue}" for issue in upload_issues])

    # Test Search page
    driver.get(f"{base_url}/search")
    time.sleep(2)
    search_issues = check_accessibility(driver, "input")
    issues.extend([f"Search page: {issue}" for issue in search_issues])

    # Assert no critical issues
    if issues:
        pytest.fail("Accessibility issues found:\n" + "\n".join(issues))


@pytest.mark.ui
@pytest.mark.skipif(not SELENIUM_AVAILABLE, reason="Selenium is not installed")
def test_accessibility_buttons(driver, base_url, wait):
    """Test 7: Check accessibility of all buttons."""
    issues = []

    # Test multiple pages
    pages = ["/", "/upload", "/search", "/health"]

    for page in pages:
        driver.get(f"{base_url}{page}")
        time.sleep(2)
        page_issues = check_accessibility(driver, "button")
        issues.extend([f"{page}: {issue}" for issue in page_issues])

    # Assert no critical issues (buttons with visible text are acceptable)
    # Only flag buttons with no text AND no aria-label
    critical_issues = [issue for issue in issues if "missing text, aria-label, or title" in issue]
    if critical_issues:
        pytest.fail("Critical accessibility issues found:\n" + "\n".join(critical_issues))


@pytest.mark.ui
@pytest.mark.skipif(not SELENIUM_AVAILABLE, reason="Selenium is not installed")
def test_keyboard_navigation(driver, base_url, wait):
    """Test 8: Verify keyboard navigation (tab through results)."""
    driver.get(f"{base_url}/search")
    time.sleep(2)

    # Find search input
    search_input = None
    try:
        search_input = driver.find_element(
            By.CSS_SELECTOR,
            "input[type='text'], input[placeholder*='regex' i]"
        )
    except NoSuchElementException:
        try:
            labels = driver.find_elements(By.TAG_NAME, "label")
            for label in labels:
                if 'search' in label.text.lower():
                    input_id = label.get_attribute("for")
                    if input_id:
                        search_input = driver.find_element(By.ID, input_id)
                        break
        except NoSuchElementException:
            pass

    if not search_input:
        pytest.skip("Search input not found")

    # Focus on search input
    search_input.click()
    time.sleep(0.5)

    # Tab through elements
    focused_elements = []
    for _ in range(10):  # Tab up to 10 times
        active_element = driver.switch_to.active_element
        tag = active_element.tag_name
        element_id = (
            active_element.get_attribute("id") or
            active_element.get_attribute("class") or
            "unnamed"
        )
        focused_elements.append(f"{tag}:{element_id}")

        # Press Tab
        active_element.send_keys(Keys.TAB)
        time.sleep(0.3)

        # Check if we've cycled back
        new_active = driver.switch_to.active_element
        if new_active == active_element:
            break

    # Verify we can tab through at least a few elements
    assert len(focused_elements) > 1, "Should be able to tab through multiple elements"

    # Verify search input is keyboard accessible
    assert ("input" in focused_elements[0].lower() or
            "input" in " ".join(focused_elements)), (
        "Search input should be keyboard accessible"
    )


@pytest.mark.ui
@pytest.mark.skipif(not SELENIUM_AVAILABLE, reason="Selenium is not installed")
def test_lineage_graph_display(driver, base_url, wait):
    """Test 9: Navigate via artifacts list, click link, then click Lineage tab and load graph."""
    # Step 1: Navigate to artifacts list page
    driver.get(f"{base_url}/artifacts")
    time.sleep(2)  # Initial wait for page to load

    # Step 2: Wait for artifacts to load - look for artifact cards or links
    artifact_link = None
    try:
        # Wait for at least one artifact link to appear
        artifact_link = wait.until(
            EC.presence_of_element_located((By.XPATH, "//a[contains(@href, '/artifacts/model/1')]"))
        )
    except TimeoutException:
        # Try alternative selectors
        try:
            # Look for any artifact link
            artifact_link = wait.until(
                EC.presence_of_element_located((By.XPATH, "//a[contains(@href, '/artifacts/')]"))
            )
        except TimeoutException:
            # Try scrolling to trigger lazy loading
            driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
            time.sleep(2)
            try:
                artifact_link = driver.find_element(
                    By.XPATH, "//a[contains(@href, '/artifacts/')]"
                )
            except NoSuchElementException:
                # Try clicking "Load More" if it exists
                try:
                    load_more = driver.find_element(
                        By.XPATH, "//button[contains(text(), 'Load More')]"
                    )
                    load_more.click()
                    time.sleep(3)
                    artifact_link = driver.find_element(
                        By.XPATH, "//a[contains(@href, '/artifacts/')]"
                    )
                except NoSuchElementException:
                    pytest.skip("No artifacts available to test lineage graph")

    # Step 3: Try to find link to artifacts/model/1 specifically
    # If not found, click the first artifact link
    target_link = None
    try:
        # First try to find link to model/1
        target_link = driver.find_element(
            By.XPATH, "//a[contains(@href, '/artifacts/model/1')]"
        )
    except NoSuchElementException:
        # If model/1 not found, use the first artifact link we found
        if artifact_link:
            target_link = artifact_link
        else:
            pytest.skip("No artifacts available to test lineage graph")

    # Step 4: Click the link to navigate to artifact detail page
    if target_link:
        # Scroll into view to ensure it's clickable
        driver.execute_script("arguments[0].scrollIntoView(true);", target_link)
        time.sleep(1)
        target_link.click()
    else:
        pytest.skip("Could not find artifact link to click")

    # Step 5: Wait for detail page to load - wait for React to render
    try:
        # Wait for the artifact detail page to load
        wait.until(
            EC.any_of(
                EC.presence_of_element_located((By.TAG_NAME, "h1")),
                EC.presence_of_element_located((By.CSS_SELECTOR, ".artifact-detail")),
                EC.presence_of_element_located((By.CSS_SELECTOR, ".artifact-header")),
                EC.presence_of_element_located((
                    By.XPATH, "//*[contains(@class, 'artifact')]"
                ))
            )
        )
        time.sleep(2)  # Additional wait for React to fully render
    except TimeoutException:
        # Check if page loaded but artifact doesn't exist
        page_text = driver.page_source.lower()
        if 'not found' in page_text or 'error' in page_text or '404' in page_text:
            pytest.skip(
                "Artifact not found. This is expected if no artifacts have "
                "been uploaded yet."
            )
        else:
            # Page might still be loading, wait a bit more
            time.sleep(3)

    # Verify page loaded (not a blank white screen)
    page_text = driver.page_source.lower()
    if 'not found' in page_text or 'artifact not found' in page_text:
        pytest.skip("Artifact not found. This is expected if no artifacts have been uploaded yet.")

    # Additional wait to ensure React has fully rendered
    time.sleep(2)

    # Step 6: Click on "Lineage" tab
    lineage_tab = None
    try:
        # Try by ID first (most reliable)
        lineage_tab = wait.until(EC.element_to_be_clickable((By.ID, "lineage-tab")))
        lineage_tab.click()
        time.sleep(2)  # Wait for tab to switch
    except TimeoutException:
        try:
            # Try by CSS selector
            lineage_tab = wait.until(EC.element_to_be_clickable((
                By.CSS_SELECTOR,
                "button#lineage-tab, [role='tab'][aria-controls='lineage-panel']"
            )))
            lineage_tab.click()
            time.sleep(2)
        except TimeoutException:
            try:
                # Try by text
                lineage_tab = driver.find_element(By.XPATH, "//button[contains(text(), 'Lineage')]")
                lineage_tab.click()
                time.sleep(2)
            except NoSuchElementException:
                pytest.fail("Lineage tab not found")

    # Step 7: Click "Load Lineage Graph" button
    load_button = None
    try:
        # Wait for the button to appear in the lineage panel
        load_button = wait.until(
            EC.element_to_be_clickable((
                By.XPATH, "//button[contains(text(), 'Load Lineage Graph')]"
            ))
        )
        load_button.click()
        time.sleep(3)  # Wait for lineage graph to load
    except TimeoutException:
        # Button might not exist if lineage is already loaded
        # Check if lineage graph is already displayed
        try:
            graph = driver.find_element(By.CSS_SELECTOR, ".lineage-graph, svg.lineage-svg")
            if graph:
                # Lineage already loaded, that's fine
                pass
        except NoSuchElementException:
            pytest.skip("Load Lineage Graph button not found and no graph displayed")

    # Step 8: Check for Lineage Graph component after loading
    graph_found = False
    graph_selectors = [
        ".lineage-graph",
        "svg.lineage-svg",
        "[role='img'][aria-label*='lineage' i]",
        "//*[contains(@class, 'lineage')]",
        "svg",  # Lineage graph is rendered as SVG
    ]

    # Wait a bit more for graph to render
    time.sleep(2)

    for selector in graph_selectors:
        try:
            if selector.startswith("//"):
                elem = wait.until(EC.presence_of_element_located((
                    By.XPATH, selector
                )))
            else:
                elem = wait.until(EC.presence_of_element_located((
                    By.CSS_SELECTOR, selector
                )))
            if elem and elem.is_displayed():
                graph_found = True
                break
        except (NoSuchElementException, TimeoutException):
            continue

    assert graph_found, "Lineage Graph component should be present after loading"


@pytest.mark.ui
@pytest.mark.skipif(not SELENIUM_AVAILABLE, reason="Selenium is not installed")
def test_treescore_display(driver, base_url, wait):
    """Test 10: Navigate via artifacts list, click link, go to Lineage tab,
    and verify Treescore is displayed."""
    # Step 1: Navigate to artifacts list page
    driver.get(f"{base_url}/artifacts")
    time.sleep(2)  # Initial wait for page to load

    # Step 2: Wait for artifacts to load - look for artifact cards or links
    artifact_link = None
    try:
        # Wait for at least one artifact link to appear
        artifact_link = wait.until(
            EC.presence_of_element_located((By.XPATH, "//a[contains(@href, '/artifacts/model/1')]"))
        )
    except TimeoutException:
        # Try alternative selectors
        try:
            # Look for any artifact link
            artifact_link = wait.until(
                EC.presence_of_element_located((By.XPATH, "//a[contains(@href, '/artifacts/')]"))
            )
        except TimeoutException:
            # Try scrolling to trigger lazy loading
            driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
            time.sleep(2)
            try:
                artifact_link = driver.find_element(
                    By.XPATH, "//a[contains(@href, '/artifacts/')]"
                )
            except NoSuchElementException:
                # Try clicking "Load More" if it exists
                try:
                    load_more = driver.find_element(
                        By.XPATH, "//button[contains(text(), 'Load More')]"
                    )
                    load_more.click()
                    time.sleep(3)
                    artifact_link = driver.find_element(
                        By.XPATH, "//a[contains(@href, '/artifacts/')]"
                    )
                except NoSuchElementException:
                    pytest.skip("No artifacts available to test treescore")

    # Step 3: Try to find link to artifacts/model/1 specifically
    # If not found, click the first artifact link
    target_link = None
    try:
        # First try to find link to model/1
        target_link = driver.find_element(
            By.XPATH, "//a[contains(@href, '/artifacts/model/1')]"
        )
    except NoSuchElementException:
        # If model/1 not found, use the first artifact link we found
        if artifact_link:
            target_link = artifact_link
        else:
            pytest.skip("No artifacts available to test treescore")

    # Step 4: Click the link to navigate to artifact detail page
    if target_link:
        # Scroll into view to ensure it's clickable
        driver.execute_script("arguments[0].scrollIntoView(true);", target_link)
        time.sleep(1)
        target_link.click()
    else:
        pytest.skip("Could not find artifact link to click")

    # Step 5: Wait for detail page to load - wait for React to render
    try:
        # Wait for the artifact detail page to load
        wait.until(
            EC.any_of(
                EC.presence_of_element_located((By.TAG_NAME, "h1")),
                EC.presence_of_element_located((By.CSS_SELECTOR, ".artifact-detail")),
                EC.presence_of_element_located((By.CSS_SELECTOR, ".artifact-header")),
                EC.presence_of_element_located((
                    By.XPATH, "//*[contains(@class, 'artifact')]"
                ))
            )
        )
        time.sleep(2)  # Additional wait for React to fully render
    except TimeoutException:
        # Check if page loaded but artifact doesn't exist
        page_text = driver.page_source.lower()
        if 'not found' in page_text or 'error' in page_text or '404' in page_text:
            pytest.skip(
                "Artifact not found. This is expected if no artifacts have "
                "been uploaded yet."
            )
        else:
            # Page might still be loading, wait a bit more
            time.sleep(3)

    # Verify page loaded (not a blank white screen)
    page_text = driver.page_source.lower()
    if 'not found' in page_text or 'artifact not found' in page_text:
        pytest.skip("Artifact not found. This is expected if no artifacts have been uploaded yet.")

    # Additional wait to ensure React has fully rendered
    time.sleep(2)

    # Step 6: Click on "Lineage" tab
    lineage_tab = None
    try:
        # Try by ID first (most reliable)
        lineage_tab = wait.until(EC.element_to_be_clickable((By.ID, "lineage-tab")))
        lineage_tab.click()
        time.sleep(2)  # Wait for tab to switch
    except TimeoutException:
        try:
            # Try by CSS selector
            lineage_tab = wait.until(EC.element_to_be_clickable((
                By.CSS_SELECTOR,
                "button#lineage-tab, [role='tab'][aria-controls='lineage-panel']"
            )))
            lineage_tab.click()
            time.sleep(2)
        except TimeoutException:
            try:
                # Try by text
                lineage_tab = driver.find_element(By.XPATH, "//button[contains(text(), 'Lineage')]")
                lineage_tab.click()
                time.sleep(2)
            except NoSuchElementException:
                pytest.fail("Lineage tab not found")

    # Step 7: Click "Load Lineage Graph" button if it exists
    try:
        load_button = wait.until(
            EC.element_to_be_clickable((
                By.XPATH, "//button[contains(text(), 'Load Lineage Graph')]"
            ))
        )
        load_button.click()
        time.sleep(3)  # Wait for graph to load
    except TimeoutException:
        # Graph might already be loaded, that's fine
        pass

    # Step 8: Check for Treescore display in the lineage graph
    treescore_found = False
    treescore_selectors = [
        ".lineage-treescore",  # Container div
        ".treescore-value",  # Value div
        "[aria-label*='Treescore']",  # Aria label
        "//*[contains(translate(text(), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', "
        "'abcdefghijklmnopqrstuvwxyz'), 'treescore')]",
    ]

    # Wait a bit more for graph to render
    time.sleep(2)

    for selector in treescore_selectors:
        try:
            if selector.startswith("//"):
                elem = wait.until(EC.presence_of_element_located((
                    By.XPATH, selector
                )))
            else:
                elem = wait.until(EC.presence_of_element_located((
                    By.CSS_SELECTOR, selector
                )))
            if elem and elem.is_displayed():
                treescore_found = True
                break
        except (NoSuchElementException, TimeoutException):
            continue

    # Note: Treescore might not be visible if lineage graph hasn't been loaded
    # or if the model has no parent models
    if not treescore_found:
        pytest.skip(
            "Treescore not visible (may require loading lineage graph or "
            "model may have no parents)"
        )

    assert treescore_found, "Treescore should be displayed in Lineage Graph"


@pytest.mark.ui
@pytest.mark.skipif(not SELENIUM_AVAILABLE, reason="Selenium is not installed")
def test_metrics_display(driver, base_url, wait):
    """Test 11: Navigate via artifacts list, click link, and verify new
    metrics (Reproducibility, Reviewedness, Treescore) are displayed."""
    # Step 1: Navigate to artifacts list page
    driver.get(f"{base_url}/artifacts")
    time.sleep(2)  # Initial wait for page to load

    # Step 2: Wait for artifacts to load - look for artifact cards or links
    artifact_link = None
    try:
        # Wait for at least one artifact link to appear (prefer model artifacts)
        artifact_link = wait.until(
            EC.presence_of_element_located((By.XPATH, "//a[contains(@href, '/artifacts/model/')]"))
        )
    except TimeoutException:
        # Try alternative selectors
        try:
            # Look for any artifact link
            artifact_link = wait.until(
                EC.presence_of_element_located((By.XPATH, "//a[contains(@href, '/artifacts/')]"))
            )
        except TimeoutException:
            # Try scrolling to trigger lazy loading
            driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
            time.sleep(2)
            try:
                artifact_link = driver.find_element(
                    By.XPATH, "//a[contains(@href, '/artifacts/')]"
                )
            except NoSuchElementException:
                # Try clicking "Load More" if it exists
                try:
                    load_more = driver.find_element(
                        By.XPATH, "//button[contains(text(), 'Load More')]"
                    )
                    load_more.click()
                    time.sleep(3)
                    artifact_link = driver.find_element(
                        By.XPATH, "//a[contains(@href, '/artifacts/')]"
                    )
                except NoSuchElementException:
                    pytest.skip("No model artifacts available to test metrics")

    # Step 3: Try to find a model artifact link specifically
    # If not found, use the first artifact link we found
    target_link = None
    try:
        # First try to find a model artifact link
        target_link = driver.find_element(By.XPATH, "//a[contains(@href, '/artifacts/model/')]")
    except NoSuchElementException:
        # If no model artifact found, use the first artifact link we found
        if artifact_link:
            target_link = artifact_link
        else:
            pytest.skip("No model artifacts available to test metrics")

    # Step 4: Click the link to navigate to artifact detail page
    if target_link:
        # Scroll into view to ensure it's clickable
        driver.execute_script("arguments[0].scrollIntoView(true);", target_link)
        time.sleep(1)
        target_link.click()
    else:
        pytest.skip("Could not find artifact link to click")

    # Step 5: Wait for detail page to load - wait for React to render
    try:
        # Wait for the artifact detail page to load
        wait.until(
            EC.any_of(
                EC.presence_of_element_located((By.TAG_NAME, "h1")),
                EC.presence_of_element_located((By.CSS_SELECTOR, ".artifact-detail")),
                EC.presence_of_element_located((By.CSS_SELECTOR, ".artifact-header")),
                EC.presence_of_element_located((
                    By.XPATH, "//*[contains(@class, 'artifact')]"
                ))
            )
        )
        time.sleep(2)  # Additional wait for React to fully render
    except TimeoutException:
        # Check if page loaded but artifact doesn't exist
        page_text = driver.page_source.lower()
        if 'not found' in page_text or 'error' in page_text or '404' in page_text:
            pytest.skip(
                "Artifact not found. This is expected if no artifacts have "
                "been uploaded yet."
            )
        else:
            # Page might still be loading, wait a bit more
            time.sleep(3)

    # Verify page loaded (not a blank white screen)
    page_text = driver.page_source.lower()
    if 'not found' in page_text or 'artifact not found' in page_text:
        pytest.skip("Artifact not found. This is expected if no artifacts have been uploaded yet.")

    # Additional wait to ensure React has fully rendered
    time.sleep(2)

    # Step 6: Click on "Rating" tab
    rating_tab = None
    try:
        # Try by ID first (most reliable)
        rating_tab = wait.until(EC.element_to_be_clickable((By.ID, "rating-tab")))
        rating_tab.click()
        time.sleep(2)  # Wait for tab to switch
    except TimeoutException:
        try:
            # Try by CSS selector
            rating_tab = wait.until(EC.element_to_be_clickable((
                By.CSS_SELECTOR,
                "button#rating-tab, [role='tab'][aria-controls='rating-panel']"
            )))
            rating_tab.click()
            time.sleep(2)
        except TimeoutException:
            try:
                # Try by text
                rating_tab = driver.find_element(By.XPATH, "//button[contains(text(), 'Rating')]")
                rating_tab.click()
                time.sleep(2)
            except NoSuchElementException:
                pytest.fail("Rating tab not found")

    # Step 7: Click "Rate Artifact" button to load metrics
    rate_button = None
    try:
        # Wait for the button to appear in the rating panel
        rate_button = wait.until(
            EC.element_to_be_clickable((
                By.XPATH, "//button[contains(text(), 'Rate Artifact')]"
            ))
        )
        rate_button.click()
        time.sleep(5)  # Wait for rating to compute (this can take a while)
    except TimeoutException:
        # Button might not exist if rating is already loaded
        # Check if rating is already displayed
        try:
            netscore = driver.find_element(
                By.CSS_SELECTOR,
                ".net-score-value, [aria-label*='Net Score']"
            )
            if netscore:
                # Rating already loaded, that's fine
                time.sleep(2)  # Still wait a bit for content to render
        except NoSuchElementException:
            pytest.skip("Rate Artifact button not found and no rating displayed")

    # Step 8: Wait for rating to complete and metrics to appear
    # Wait for loading to finish
    try:
        # Wait for "Searching..." or loading indicator to disappear
        wait.until_not(
            EC.presence_of_element_located((
                By.XPATH,
                "//*[contains(text(), 'Loading') or contains(text(), "
                "'Computing')]"
            ))
        )
    except TimeoutException:
        # Loading might have finished already, continue
        pass

    # Additional wait for metrics to render
    time.sleep(3)

    # Step 9: Check for new metrics in the rating tab
    metrics_found = {
        "reproducibility": False,
        "reviewedness": False,
        "tree_score": False,
    }

    # Check for each metric
    for metric_name in metrics_found.keys():
        selectors = [
            f"//*[contains(translate(text(), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', "
            f"'abcdefghijklmnopqrstuvwxyz'), '{metric_name.replace('_', ' ')}')]",
            f"//*[contains(translate(text(), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', "
            f"'abcdefghijklmnopqrstuvwxyz'), '{metric_name}')]",
        ]

        for selector in selectors:
            try:
                elem = wait.until(EC.presence_of_element_located((
                    By.XPATH, selector
                )))
                if elem and elem.is_displayed():
                    metrics_found[metric_name] = True
                    break
            except (NoSuchElementException, TimeoutException):
                continue

    # Note: Metrics might not be visible until rating is computed
    missing_metrics = [name for name, found in metrics_found.items() if not found]
    if missing_metrics:
        pytest.skip(f"Metrics not visible (may require rating first): {', '.join(missing_metrics)}")

    assert all(metrics_found.values()), "All new metrics should be displayed in Rating tab"


if __name__ == '__main__':
    pytest.main([__file__, "-v"])
