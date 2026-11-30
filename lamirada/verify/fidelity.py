"""verify fidelity (contract §12): every published article passes the §7 checker."""

from lamirada import fidelity, store


def main(args):
    failures = []
    for article in store.load_articles(args.content):
        if article.get("status") != "published":
            continue
        for kind, value, field in fidelity.check(article):
            failures.append(f"{article['slug']}\t{field}\t{kind}\t{value}")
    if failures:
        for line in failures:
            print(line)
        return 1
    print("OK")
    return 0
