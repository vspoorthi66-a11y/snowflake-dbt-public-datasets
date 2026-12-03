"""Shared helpers for the dataset loaders.

Credentials are read ONLY from environment variables — never from a file
in this repo, and never hard-coded:

    SNOWFLAKE_ACCOUNT   e.g. xy12345.us-east-1  (account identifier)
    SNOWFLAKE_USER
    SNOWFLAKE_PASSWORD
    SNOWFLAKE_ROLE      (default ACCOUNTADMIN)
    SNOWFLAKE_WAREHOUSE (default COMPUTE_WH)
    SNOWFLAKE_DATABASE  (default PUBLIC_DATA)
    SNOWFLAKE_SCHEMA    (default RAW)
"""

import os
import urllib.request


def snowflake_env():
    """Return the Snowflake connection kwargs from env vars.

    Raises a clear error naming the missing variable instead of
    failing later inside the connector with a cryptic message.
    """
    missing = [v for v in ("SNOWFLAKE_ACCOUNT", "SNOWFLAKE_USER", "SNOWFLAKE_PASSWORD")
               if not os.environ.get(v)]
    if missing:
        raise SystemExit(
            "Missing Snowflake credentials: " + ", ".join(missing) + ". "
            "Export them first, e.g.:\n"
            "  export SNOWFLAKE_ACCOUNT='<account>' SNOWFLAKE_USER='<user>' "
            "SNOWFLAKE_PASSWORD='<password>'"
        )
    return {
        "account": os.environ["SNOWFLAKE_ACCOUNT"],
        "user": os.environ["SNOWFLAKE_USER"],
        "password": os.environ["SNOWFLAKE_PASSWORD"],
        "role": os.environ.get("SNOWFLAKE_ROLE", "ACCOUNTADMIN"),
        "warehouse": os.environ.get("SNOWFLAKE_WAREHOUSE", "COMPUTE_WH"),
        "database": os.environ.get("SNOWFLAKE_DATABASE", "PUBLIC_DATA"),
        "schema": os.environ.get("SNOWFLAKE_SCHEMA", "RAW"),
    }


def connect():
    """Open a Snowflake connection using env-var credentials."""
    import snowflake.connector

    return snowflake.connector.connect(**snowflake_env())


def download(url, dest_path):
    """Download a URL to a local path (used by the loaders)."""
    print(f"Downloading {url}\n  -> {dest_path}")
    urllib.request.urlretrieve(url, dest_path)
    size = os.path.getsize(dest_path)
    print(f"  {size:,} bytes")
    return dest_path
