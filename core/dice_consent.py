"""Narrow, repeatable cookie-banner handling for Dice pages."""
from urllib.parse import urlparse
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.common.exceptions import TimeoutException, WebDriverException


def is_dice_url(url):
    host = (urlparse(url).hostname or '').lower()
    return host == 'dice.com' or host.endswith('.dice.com')


def accept_dice_cookies(driver, timeout=2, log=print):
    if not is_dice_url(driver.current_url):
        return False

    def accept(d):
        if not is_dice_url(d.current_url):
            return False
        # Known consent platforms; no page-wide generic 'Accept' click.
        selectors = (
            '#onetrust-accept-btn-handler',
            '#CybotCookiebotDialogBodyLevelButtonLevelOptinAllowAll',
            '[data-testid="cookie-accept-all"]',
        )
        for selector in selectors:
            for button in d.find_elements(By.CSS_SELECTOR, selector):
                if button.is_displayed() and button.is_enabled():
                    button.click()
                    return True
        for container in d.find_elements(By.CSS_SELECTOR,
                '[role="dialog"], [id*="cookie"], [id*="consent"], [class*="cookie-banner"]'):
            if not container.is_displayed() or 'cookie' not in container.text.lower():
                continue
            for button in container.find_elements(By.CSS_SELECTOR, 'button, [role="button"]'):
                if ' '.join(button.text.lower().split()) in {'accept', 'i accept', 'accept all', 'accept cookies', 'accept all cookies', 'allow all'}:
                    if button.is_displayed() and button.is_enabled():
                        button.click()
                        return True
        return False

    try:
        accepted = WebDriverWait(driver, timeout, poll_frequency=0.25,
                                  ignored_exceptions=(WebDriverException,)).until(accept)
        if accepted:
            log('[Dice] Cookie consent accepted.')
        return bool(accepted)
    except TimeoutException:
        return False


def dice_login_confirmed(driver):
    """Require account UI evidence; public search pages are not login evidence."""
    if not is_dice_url(driver.current_url):
        return False
    path = urlparse(driver.current_url).path.lower().rstrip('/')
    if any(part in path for part in ('login', 'sign-in', 'signin', 'register')):
        return False

    # Direct authenticated page URLs that only logged-in users can reach (Dice redirects guests to /dashboard/login)
    if path in ('/home-feed', '/dashboard/profiles', '/dashboard/alerts', '/dashboard/connections', '/my-jobs', '/settings', '/recommended-jobs'):
        return True

    # Check for DOM evidence of logged-in user UI (including 2026 Next.js selectors and elements inside collapsed nav menus)
    account_selectors = (
        '[data-testid="profile-overview"]',
        '[data-testid="online-status-indicator"]',
        '[data-testid="nav-profile-link"]',
        '[data-testid="sign-out-button"]',
        'a[href*="/dashboard/profile"]',
        'a[href*="/dashboard/profiles"]',
        'a[href*="/my-jobs"]',
        'a[href*="/settings"]',
        'a[href*="/logout"]',
        'button[aria-label="Sign out"]',
    )
    for selector in account_selectors:
        elements = driver.find_elements(By.CSS_SELECTOR, selector)
        if elements:
            return True

    # Check for visible profile avatar button in top header
    try:
        header_buttons = driver.find_elements(By.CSS_SELECTOR, 'header button[aria-haspopup="true"], header button[aria-label]')
        for btn in header_buttons:
            aria = (btn.get_attribute('aria-label') or '').lower()
            if aria and aria not in ('dice home', 'dice logo', 'toggle menu', 'search', 'location field', 'messages', 'connect'):
                return True
    except Exception:
        pass

    return False
