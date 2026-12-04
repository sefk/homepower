"""Which collectors run, based on what's configured in settings/.env.

A source with no credentials simply doesn't run — its absence shows up
honestly as unknown coverage, not as an error."""

import logging

from django.conf import settings

from .base import Collector
from .envoy import EnvoyCollector
from .hottub_estimate import HotTubEstimateCollector
from .macmon import MacmonCollector
from .navien import NavienCollector
from .nut import NutCollector
from .pge import PgeGasCollector
from .pge_rates import PgeRatesCollector
from .solaredge import SolarEdgeCollector
from .solaredge_auth import SolarEdgeAuth
from .tesla import TeslaCollector

logger = logging.getLogger(__name__)


def enabled_collectors() -> list[Collector]:
    collectors: list[Collector] = []
    if settings.ENPHASE_USERNAME and settings.ENPHASE_PASSWORD:
        collectors.append(
            EnvoyCollector(
                host=settings.ENVOY_HOST,
                username=settings.ENPHASE_USERNAME,
                password=settings.ENPHASE_PASSWORD,
                token_file=settings.ENPHASE_TOKEN_FILE,
            )
        )
    else:
        logger.warning("envoy: no Enlighten credentials in .env, collector disabled")
    if (
        settings.SOLAREDGE_USERNAME
        and settings.SOLAREDGE_PASSWORD
        and settings.SOLAREDGE_SITE_ID
    ):
        collectors.append(
            SolarEdgeCollector(
                auth=SolarEdgeAuth(
                    username=settings.SOLAREDGE_USERNAME,
                    password=settings.SOLAREDGE_PASSWORD,
                    token_file=settings.SOLAREDGE_TOKEN_FILE,
                ),
                site_id=settings.SOLAREDGE_SITE_ID,
            )
        )
    else:
        logger.warning("solaredge: no portal login/site id in .env, collector disabled")
    if settings.TESLA_CLIENT_ID and settings.TESLA_REFRESH_TOKEN:
        collectors.append(
            TeslaCollector(
                client_id=settings.TESLA_CLIENT_ID,
                client_secret=settings.TESLA_CLIENT_SECRET,
                refresh_token=settings.TESLA_REFRESH_TOKEN,
                token_file=settings.TESLA_TOKEN_FILE,
                usage_file=settings.TESLA_USAGE_FILE,
                monthly_budget=settings.TESLA_MONTHLY_REQUEST_BUDGET,
                vin=settings.TESLA_VIN or None,
                region=settings.TESLA_REGION,
                home_lat=settings.HOME_LAT,
                home_lon=settings.HOME_LON,
            )
        )
    else:
        logger.warning("tesla: no client id/refresh token in .env, collector disabled")
    if settings.PGE_USERNAME and settings.PGE_PASSWORD:
        collectors.append(
            PgeGasCollector(
                username=settings.PGE_USERNAME,
                password=settings.PGE_PASSWORD,
                login_file=settings.PGE_LOGIN_FILE,
            )
        )
        collectors.append(
            PgeRatesCollector(
                username=settings.PGE_USERNAME,
                password=settings.PGE_PASSWORD,
                login_file=settings.PGE_LOGIN_FILE,
            )
        )
    else:
        logger.warning("pge_gas: no PG&E login in .env, collector disabled")
    if settings.NAVIEN_USERNAME and settings.NAVIEN_PASSWORD:
        collectors.append(
            NavienCollector(
                username=settings.NAVIEN_USERNAME, password=settings.NAVIEN_PASSWORD
            )
        )
    else:
        logger.warning("navien: no NaviLink login in .env, collector disabled")
    if settings.MACMON_PATH:
        collectors.append(
            MacmonCollector("daphne", "Daphne", macmon_path=settings.MACMON_PATH)
        )
    else:
        logger.warning("daphne: macmon not installed, collector disabled")
    if settings.MACMON_STUDIO_URL:
        collectors.append(
            MacmonCollector("studio", "Studio", url=settings.MACMON_STUDIO_URL)
        )
    else:
        logger.warning("studio: no MACMON_STUDIO_URL in .env, collector disabled")
    if settings.NUT_HOST:
        collectors.append(
            NutCollector(host=settings.NUT_HOST, ups=settings.NUT_UPS_NAME)
        )
    else:
        logger.warning("closet: no NUT_HOST in .env, collector disabled")
    # Derived from the database alone: always on, no credentials.
    collectors.append(HotTubEstimateCollector())
    return collectors
