"""Per-user rate limits for the endpoints that cost the most (M20).

They protect the server's CPU. Generous for one person working, tight enough to stop a runaway
script. Limits are in-process like the login limits (see TECHNICAL_DEBT: shared limiter once
there are several instances).
"""

from forge_app.platform.ratelimit import RateLimiter

# Assistant messages.
messages_by_user = RateLimiter(limit=30, window_seconds=60)
# Spreadsheet previews and imports, defect evidence uploads.
uploads_by_user = RateLimiter(limit=30, window_seconds=60)
# Test-case exports and report exports (PDF and Word rendering is CPU-heavy).
exports_by_user = RateLimiter(limit=20, window_seconds=60)

ALL = (messages_by_user, uploads_by_user, exports_by_user)
