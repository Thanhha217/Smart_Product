"""The staging stack must never touch the live one (CLAUDE.md freeze, GPU host shared with Viral).

    python -m pytest -q scripts/tests        (needs pyyaml)
"""
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
STAGING = yaml.safe_load((ROOT / "docker-compose.staging.yml").read_text(encoding="utf-8"))
LIVE = yaml.safe_load((ROOT / "docker-compose.dev.yml").read_text(encoding="utf-8"))
SERVICES = STAGING["services"]

LIVE_CONTAINERS = {s.get("container_name") for s in LIVE["services"].values()} - {None}
LIVE_IMAGES = {s.get("image") for s in LIVE["services"].values() if s.get("build")} - {None}
# live site ports + 8000 (Viral) + 8800 (live gateway on the GPU host)
FORBIDDEN_PORTS = {"8000", "8800", "8001", "8008", "8061", "8067", "8070", "8100", "5173", "5432",
                   "9092", "29092", "8080", "8081", "8191", "11434"}


def _host_port(mapping: str) -> str:
    # "${STAGING_API_PORT:-18000}:8000" -> default host port "18000"
    host = str(mapping).rsplit(":", 1)[0]
    if host.startswith("${"):
        host = host.split(":-", 1)[1].rstrip("}")
    return host


def test_project_and_network_have_their_own_names():
    assert STAGING["name"] == "carbonsense-staging"
    assert all(n.get("name", "").startswith("carbonsense-staging") for n in STAGING["networks"].values())


@pytest.mark.parametrize("name", sorted(SERVICES))
def test_container_names_are_staging_only(name):
    container = SERVICES[name].get("container_name", "")
    assert container.startswith("staging-") and container not in LIVE_CONTAINERS


@pytest.mark.parametrize("name", sorted(n for n, s in SERVICES.items() if s.get("build")))
def test_built_images_never_reuse_a_live_tag(name):
    image = SERVICES[name].get("image", "")
    assert image.startswith("carbonsense-staging-") and image not in LIVE_IMAGES


def test_no_published_port_collides_with_live_or_viral():
    published = [_host_port(p) for s in SERVICES.values() for p in s.get("ports", [])]
    assert published and not set(published) & FORBIDDEN_PORTS, published


def test_volumes_are_not_the_live_ones():
    live_volumes = set(LIVE.get("volumes", {}))
    for service in SERVICES.values():
        for v in service.get("volumes", []):
            source = str(v).split(":", 1)[0]
            if not source.startswith("."):
                assert source in STAGING["volumes"] and source not in live_volumes, v


def test_model_weights_are_mounted_read_only():
    """Marqo-Ecommerce-L / BiRefNet weights: one read-only directory, never a volume a service can write."""
    for name in ("clip-provider", "etl-worker"):
        mounts = [str(v) for v in SERVICES[name].get("volumes", []) if str(v).split(":")[1:2] == ["/models"]]
        assert mounts == ["./models:/models:ro"], name


def test_no_gpu_model_server_and_llm_calls_off():
    assert not any("ollama" in name or "ollama" in str(s.get("image", "")) for name, s in SERVICES.items())
    assert SERVICES["etl-worker"]["environment"]["CO2E_USE_LLM"] == "0"
    assert SERVICES["ranking-system"]["environment"]["RANKING_LLM_EXPLANATIONS"] == "0"


def test_every_service_has_a_memory_limit():
    for name, service in SERVICES.items():
        assert service.get("deploy", {}).get("resources", {}).get("limits", {}).get("memory"), name


def test_crawler_only_runs_on_demand():
    assert SERVICES["crawler"]["profiles"] == ["crawl"] and SERVICES["crawler"]["restart"] == "no"
    assert SERVICES["flaresolverr"]["profiles"] == ["crawl"]


@pytest.mark.parametrize("name", ["etl-worker", "ranking-system", "db-search", "assistant"])
def test_database_users_wait_until_postgres_accepts_connections(name):
    """db-search creates the unaccent extension at startup; on a fresh database that failed when it
    started before Postgres was ready (staging run 07/12/2026: /api/search returned 500)."""
    assert SERVICES[name]["depends_on"]["database"]["condition"] == "service_healthy"


def test_clip_model_cache_survives_a_rebuild():
    # 07/12/2026: every rebuild downloaded the OpenCLIP model again (~35 min) while etl-worker waited
    clip = STAGING["services"]["clip-provider"]
    cache = clip["environment"]["HF_HOME"]
    assert any(v.split(":")[0] == "staging-clip-cache" and v.split(":")[1] == cache for v in clip["volumes"])
    assert "staging-clip-cache" in STAGING["volumes"]
