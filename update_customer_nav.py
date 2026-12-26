"""One-time navigation update. Run from your Flask project directory.

Usage: python update_customer_nav.py templates
This edits only customer-facing navigation/links in the existing pages,
keeps all other code, and backs up the original files before editing.
"""
from pathlib import Path
from datetime import datetime
import argparse
import re
import shutil

GUEST = "/collection"  # Adjust only if your Flask public collection path differs.
SHOP = "{{url_for('shop_dashboard')}}"
SIGN = "{{url_for('sign')}}"
DEST = "{% if session.get('account_id') %}" + SHOP + "{% else %}" + GUEST + "{% endif %}"
LABEL = "{% if session.get('account_id') %}Shop{% else %}Collections{% endif %}"
FILES = ("user_dashboard.html", "shop_dash.html", "product_detail.html", "cart.html", "about.html", "contact.html")

def update_navigation(source):
    # All catalogue links on existing customer pages respect the session.
    source = re.sub(r'href="/shop_dash(?P<query>\?category=[^"]+)?"',
                    lambda m: 'href="' + DEST + (m.group("query") or "") + '"', source)
    # The navbar and footer label switch together with their destinations.
    pattern = r'(href="' + re.escape(DEST) + r'"(?:\s+aria-current="page")?>)Collections?(</a>)'
    source = re.sub(pattern, lambda m: m.group(1) + LABEL + m.group(2), source)
    # Remove the old JavaScript hook which bypassed the dedicated login page.
    source = source.replace('href="/login" data-google-login', 'href="' + SIGN + '"')
    return source

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("templates", nargs="?", default="templates", type=Path)
    args = parser.parse_args()
    root = args.templates.resolve()
    if not root.is_dir():
        parser.error(f"Templates folder not found: {root}")
    backups = root.parent / ("template_nav_backup_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
    changed = 0
    for name in FILES:
        path = root / name
        if not path.is_file():
            print(f"Skipped (not found): {name}")
            continue
        # Preserve existing newline style.
        with path.open("r", encoding="utf-8", newline="") as handle:
            original = handle.read()
        revised = update_navigation(original)
        if revised == original:
            print(f"No matching old navigation links: {name}")
            continue
        backups.mkdir(exist_ok=True)
        shutil.copy2(path, backups / name)
        with path.open("w", encoding="utf-8", newline="") as handle:
            handle.write(revised)
        print(f"Updated: {name}")
        changed += 1
    print(f"Completed: {changed} file(s).")
    if changed:
        print(f"Original templates backed up to: {backups}")

if __name__ == "__main__":
    main()
