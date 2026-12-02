"""One-off script: load the launch templates into a local TemplateStore for manual testing."""
from notifications.templates import TemplateStore

LAUNCH_TEMPLATES = [
    ("order_shipped", "email", "Your order {{ order_id }} has shipped.", "Order shipped"),
    ("password_reset", "sms", "Your reset code is {{ code }}.", None),
]


def main() -> None:
    store = TemplateStore()
    for name, channel, body, subject in LAUNCH_TEMPLATES:
        tpl = store.publish(name, channel, body, subject)
        print(f"published {tpl.name} v{tpl.version}")


if __name__ == "__main__":
    main()
