"""Django application configuration for the IT support issue tracker."""

from django.apps import AppConfig
from django.core.checks import Error, register
from django.contrib.staticfiles.finders import find


def check_required_static_assets(app_configs, **kwargs):
    """Ensure the SPA's required static assets exist and can be discovered."""

    missing_assets = [
        asset
        for asset in ('css/styles.css', 'js/app.js')
        if not find(asset)
    ]
    if not missing_assets:
        return []

    return [
        Error(
            'Required application static asset is missing: ' + asset,
            id='itsupportapp.E001',
        )
        for asset in missing_assets
    ]


class ItsupportappConfig(AppConfig):
    name = 'itsupportapp'

    def ready(self):
        register(check_required_static_assets)
