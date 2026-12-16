# Bosch Dry

Bosch Dry is a Home Assistant custom integration for Bosch 6000i and 8000i
dehumidifiers connected through HomeCom Easy. The integration checks the model
reported by Bosch and creates entities only for supported dry models.

The documentation covers installation, supported devices, development, and the
integration's Python code. The code reference is generated from source
docstrings when GitHub Actions builds this site.

## Supported devices

The integration recognizes `dry_6000i` and `dry_8000i` model identifiers,
including versioned identifiers such as `dry_8000i_v2`. Other Bosch devices
are ignored.

It provides a dehumidifier control, humidity and temperature sensors, and
status sensors for the water tank, defrosting, condensate pump, and idle state.

```{toctree}
:maxdepth: 2
:caption: Guides

getting-started
supported-devices
development
api-reference
repository-structure
```

## Project links

- [Source code on GitHub](https://github.com/mcodytime/bosch-dry-hass)
- [Report an issue](https://github.com/mcodytime/bosch-dry-hass/issues)
- [Contribution guide](https://github.com/mcodytime/bosch-dry-hass/blob/feat/bosch-dry-integration/CONTRIBUTING.md)
