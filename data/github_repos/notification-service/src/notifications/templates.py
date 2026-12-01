"""Versioned template store and rendering."""
from __future__ import annotations

from dataclasses import dataclass, field

from jinja2 import Environment, StrictUndefined, select_autoescape

_env = Environment(autoescape=select_autoescape(["html"]), undefined=StrictUndefined)


@dataclass
class Template:
    name: str
    version: int
    channel: str          # "email" or "sms"
    subject: str | None
    body: str


@dataclass
class TemplateStore:
    """In-memory store; production uses the `templates` table in PostgreSQL."""
    _templates: dict[str, list[Template]] = field(default_factory=dict)

    def publish(self, name: str, channel: str, body: str, subject: str | None = None) -> Template:
        if channel not in ("email", "sms"):
            raise ValueError(f"unsupported channel: {channel}")
        versions = self._templates.setdefault(name, [])
        tpl = Template(name=name, version=len(versions) + 1, channel=channel,
                       subject=subject, body=body)
        versions.append(tpl)
        return tpl

    def get(self, name: str, version: int | None = None) -> Template:
        versions = self._templates.get(name)
        if not versions:
            raise KeyError(name)
        return versions[-1] if version is None else versions[version - 1]

    def render(self, name: str, variables: dict, version: int | None = None) -> tuple[str | None, str]:
        tpl = self.get(name, version)
        subject = _env.from_string(tpl.subject).render(**variables) if tpl.subject else None
        return subject, _env.from_string(tpl.body).render(**variables)
