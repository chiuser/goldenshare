"""Keep the full CLI out of the collector's spawned request processes."""

if __name__ == "__main__":
    from src.cli import app

    app(prog_name="goldenshare")
