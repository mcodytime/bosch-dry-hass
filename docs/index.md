# Bosch Dry

> **Unofficial community integration.** This project is independent of Bosch.
> Bosch does not endorse, sponsor or support it. Product names and trademarks
> are used solely to identify compatible products and services.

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

## License and attribution

Bosch Dry is distributed under the [MIT License](https://github.com/mcodytime/bosch-dry-hass/blob/main/LICENSE). It includes
code adapted from [bosch-homecom-hass](https://github.com/serbanb11/bosch-homecom-hass)
and uses [homecom_alt](https://github.com/serbanb11/homecom_alt) as a separate
dependency. Both projects are MIT-licensed by serbanb11.

See [NOTICE](https://github.com/mcodytime/bosch-dry-hass/blob/main/NOTICE) for credits. Keep `LICENSE` and `NOTICE` with
the integration when copying or redistributing it.

```{toctree}
:maxdepth: 2
:caption: Guides

getting-started
supported-devices
development
architecture-graph
api-reference
repository-structure
```

## Project links

- [Source code on GitHub](https://github.com/mcodytime/bosch-dry-hass)
- [Report an issue](https://github.com/mcodytime/bosch-dry-hass/issues)
- [Contribution guide](https://github.com/mcodytime/bosch-dry-hass/blob/main/CONTRIBUTING.md)
