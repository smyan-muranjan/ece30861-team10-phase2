def resolve_db_path() -> Path:
    """Resolve the database path using env var, project root, or user cache."""
    env_db = os.environ.get("DB_PATH") or os.environ.get("ACME_DB")
    if env_db:
        path = Path(env_db)
        logger.info("Using database path from environment variable: %s", path)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)  # Fixed instance call
        except OSError as e:
            logger.warning("Could not create parent directory for DB_PATH %s: %s", path, e)
        return path.resolve()
    try:
        start_path = Path.cwd()
    except Exception as e:
        start_path = Path.home()
        logger.warning("Could not get cwd (%s), starting from %s", e, start_path)
    proj_root = _find_project_root(start_path)
    if proj_root:
        path = proj_root / ".acme" / "state.sqlite"
        logger.info("Using database path in project root: %s", path)
        try:
            db_path_str = os.getenv("DB_PATH", "./data/packages.db")
            db_path = Path(db_path_str)
            db_path.parent.mkdir(parents=True, exist_ok=True)  # Fixed instance call
        except OSError as e:
            logger.warning("Could not create .acme directory in %s: %s", proj_root, e)
        return path.resolve()
    cache_base = _user_cache_base()
    path = cache_base / "state.sqlite"
    logger.info("Using database path in user cache: %s", path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)  # Only the instance method
    except OSError as e:
        logger.warning("Could not create user cache directory %s: %s", cache_base, e)
    return path.resolve()
