"""Single source of truth for CritiRead runtime version and GitHub release endpoints."""

APP_VERSION = "0.1.3"
GITHUB_REPO_SLUG = "qingchuannaitang/CritiRead"
GITHUB_RELEASES_URL = f"https://github.com/{GITHUB_REPO_SLUG}/releases"
GITHUB_LATEST_RELEASE_API = (
    f"https://api.github.com/repos/{GITHUB_REPO_SLUG}/releases/latest"
)
