"""Run isolated tests and check the successful response coverage of the dashboard."""
import collections
import unittest

from dashboard.app import app


def main():
    seen = collections.defaultdict(set)

    @app.middleware("http")
    async def record(request, call_next):
        response = await call_next(request)
        route = request.scope.get("route")
        if route:
            seen[(request.method, route.path)].add(response.status_code)
        return response

    result = unittest.TextTestRunner().run(unittest.defaultTestLoader.discover("."))
    missing = []
    for path, methods in app.openapi()["paths"].items():
        for method in methods:
            key = method.upper(), path
            codes = seen[key]
            expected = 202 if key == ("POST", "/jobs") else 200
            print(*key, sorted(codes))
            if expected not in codes:
                missing.append(key)
    if missing:
        print("Missing expected successes", missing)
    return int(bool(missing) or not result.wasSuccessful())


if __name__ == "__main__":
    raise SystemExit(main())
