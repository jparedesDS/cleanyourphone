"""Plain-language texts for `cleanyourphone connect` (CLI messages and the local page)."""
from __future__ import annotations

import locale
import os

# event code -> (message, next). English, ASCII only.
MESSAGES: dict[str, tuple[str, str]] = {
    "adb_missing": (
        "ADB (the tool that talks to the phone) is not installed on this computer.",
        "Install Android Platform-Tools with the command shown, then run connect again.",
    ),
    "adb_too_old": (
        "The installed ADB is too old for Wi-Fi pairing (version 31.0.0 or newer is needed).",
        "Update Android Platform-Tools with the command shown, then run connect again.",
    ),
    "multiple_devices": (
        "More than one phone is connected.",
        "Unplug the others or choose which phone to use, then run connect again.",
    ),
    "choose_method": (
        "No phone is connected yet.",
        "Choose how to connect: Wi-Fi (Android 11 or newer) or a USB cable.",
    ),
    "connected": ("The phone is connected and ready.", ""),
    "qr": (
        "On the phone, scan the QR code shown on the page.",
        "Open Settings, Developer options, Wireless debugging, then Pair device with QR code.",
    ),
    "waiting_scan": ("Waiting for the phone to scan the QR code...", ""),
    "paired": ("The phone accepted the pairing. Finishing the connection...", ""),
    "mdns_unavailable": (
        "This computer could not find the phone on the Wi-Fi network automatically.",
        "Check that both are on the same Wi-Fi, or use the pairing code option or a USB cable.",
    ),
    "pair_failed": (
        "Pairing did not work.",
        "Keep the phone on the Pair device screen, make sure both are on the same Wi-Fi, "
        "and try again.",
    ),
    "connect_failed": (
        "The phone paired but the connection did not open.",
        "Turn Wireless debugging off and on again on the phone, then run connect again.",
    ),
    "usb_waiting": ("Waiting for a phone on the USB cable...", ""),
    "usb_unauthorized": (
        "The phone is asking to allow this computer.",
        "Look at the phone screen, tick Always allow, and tap Allow.",
    ),
    "usb_offline": (
        "The phone is connected but not answering.",
        "Unplug the cable, plug it back in, and unlock the phone.",
    ),
    "usb_no_permission": (
        "This computer is not allowed to use the phone over USB.",
        "On Linux, install the Android udev rules or run with the right permissions, "
        "then replug the phone.",
    ),
    "usb_debugging_off": (
        "The phone is seen, but USB debugging is off.",
        "Turn on USB debugging in Developer options and replug the phone.",
    ),
    "usb_driver_missing": (
        "Windows sees the phone but has no driver for it.",
        "Install the phone maker's USB driver (or the Google USB driver), then replug the phone.",
    ),
    "usb_not_seen": (
        "No phone was detected on the USB cable.",
        "Try another cable (some only charge), another USB port, and set USB mode to "
        "File transfer.",
    ),
    "code_waiting": ("Waiting for the six-digit pairing code...", ""),
    "code_invalid": (
        "That pairing code or address was not accepted.",
        "Check the numbers on the phone's pairing dialog and try again.",
    ),
    "timeout": (
        "Timed out waiting for the phone.",
        "Run connect again and follow the steps on the phone a little faster, "
        "or try a USB cable.",
    ),
    "interrupted": ("Stopped. Nothing was changed on the phone.", ""),
}

# `timeout` after `connect --usb`: the person already has the cable in, so do not suggest one.
USB_TIMEOUT_NEXT = (
    "Run connect again. Check that the cable is plugged in, the phone is unlocked and "
    "USB debugging is on."
)

PAGE_TEXT: dict[str, dict[str, str]] = {
    "en": {
        "title": "Connect your phone",
        "intro": "Follow these three steps on the phone. You do not need to type anything.",
        "step_dev_options": (
            "Open Settings and find Developer options. If you cannot see it, see the tips "
            "for your phone brand below."
        ),
        "step_wireless": (
            "In Developer options, turn on Wireless debugging. Keep the phone on the same "
            "Wi-Fi as this computer. Then tap the words \"Wireless debugging\" "
            "(not only the switch)."
        ),
        "step_scan": (
            "Tap \"Pair device with QR code\" and point the phone camera at the code "
            "on this page."
        ),
        "after_scan": (
            "When the phone shows the pairing succeeded, come back to the terminal. "
            "If the phone asks \"Allow debugging?\", tap Allow."
        ),
        "usb_title": "Using a USB cable instead",
        "usb_steps": (
            "1. Plug the phone into the computer with a data cable. "
            "2. Unlock the phone. "
            "3. Turn on USB debugging in Developer options. "
            "4. If the phone asks \"Allow USB debugging?\", tick Always allow and tap Allow."
        ),
        "brand_title": "Cannot find Developer options? Tips by brand",
    },
    "es": {
        "title": "Conecta tu teléfono",
        "intro": "Sigue estos tres pasos en el teléfono. No necesitas escribir nada.",
        "step_dev_options": (
            "Abre Ajustes y busca Opciones para desarrolladores. Si no aparece, mira abajo "
            "los consejos según la marca de tu teléfono."
        ),
        "step_wireless": (
            "En Opciones para desarrolladores, activa Depuración inalámbrica. Mantén el "
            "teléfono en la misma red Wi-Fi que este ordenador. Luego toca las palabras "
            "\"Depuración inalámbrica\" (no solo el interruptor)."
        ),
        "step_scan": (
            "Toca \"Vincular dispositivo con código QR\" y apunta la cámara del teléfono "
            "al código de esta página."
        ),
        "after_scan": (
            "Cuando el teléfono indique que se vinculó, vuelve a la terminal. Si el teléfono "
            "pregunta \"¿Permitir depuración?\", toca Permitir."
        ),
        "usb_title": "Usar un cable USB en su lugar",
        "usb_steps": (
            "1. Conecta el teléfono al ordenador con un cable de datos. "
            "2. Desbloquea el teléfono. "
            "3. Activa la Depuración USB en Opciones para desarrolladores. "
            "4. Si el teléfono pregunta \"¿Permitir la depuración USB?\", marca Permitir "
            "siempre y toca Permitir."
        ),
        "brand_title": "¿No encuentras Opciones para desarrolladores? Consejos por marca",
    },
}

BRAND_NOTES: dict[str, dict[str, str]] = {
    "en": {
        "samsung": (
            "Samsung: Settings, About phone, Software information, tap Build number seven "
            "times. Then Developer options appears at the bottom of Settings."
        ),
        "xiaomi": (
            "Xiaomi, Redmi, POCO: Settings, About phone, tap OS version or HyperOS version "
            "seven times. Developer options is under Additional settings."
        ),
        "oneplus_oppo_realme": (
            "OnePlus, OPPO, realme: Settings, About device, Version, tap Build number seven "
            "times. Developer options is under Settings, System settings (or Additional "
            "settings)."
        ),
        "motorola": (
            "Motorola: Settings, About phone, tap Build number seven times. "
            "Developer options is under Settings, System."
        ),
        "pixel": (
            "Pixel and most other phones: Settings, About phone, tap Build number seven "
            "times. Developer options is under Settings, System."
        ),
    },
    "es": {
        "samsung": (
            "Samsung: Ajustes, Acerca del teléfono, Información del software, toca siete "
            "veces Número de compilación. Después aparece Opciones para desarrolladores "
            "al final de Ajustes."
        ),
        "xiaomi": (
            "Xiaomi, Redmi, POCO: Ajustes, Acerca del teléfono, toca siete veces Versión "
            "del SO o Versión de HyperOS. Opciones para desarrolladores está en Ajustes "
            "adicionales."
        ),
        "oneplus_oppo_realme": (
            "OnePlus, OPPO, realme: Ajustes, Acerca del dispositivo, Versión, toca siete "
            "veces Número de compilación. Opciones para desarrolladores está en Ajustes, "
            "Sistema (o Ajustes adicionales)."
        ),
        "motorola": (
            "Motorola: Ajustes, Acerca del teléfono, toca siete veces Número de "
            "compilación. Opciones para desarrolladores está en Ajustes, Sistema."
        ),
        "pixel": (
            "Pixel y la mayoría de los demás teléfonos: Ajustes, Acerca del teléfono, toca "
            "siete veces Número de compilación. Opciones para desarrolladores está en "
            "Ajustes, Sistema."
        ),
    },
}

_DOWNLOAD = "https://developer.android.com/tools/releases/platform-tools"


def pick_lang(explicit: str | None) -> str:
    """Page language: explicit en/es wins, else the system locale, else English."""
    if explicit in ("en", "es"):
        return explicit
    try:
        name = locale.getlocale()[0]
    except Exception:  # noqa: BLE001 - an odd locale setup must not break connect
        name = None
    name = name or os.environ.get("LANG", "")
    return "es" if name.lower().startswith(("es", "spanish")) else "en"


def install_hint(system: str) -> str:
    if system == "Windows":
        return "winget install --id Google.PlatformTools -e --accept-source-agreements --accept-package-agreements"
    if system == "Darwin":
        return "brew install --cask android-platform-tools"
    return (
        "sudo apt install adb (if it is 31.0.0 or newer), otherwise download "
        f"Platform-Tools from {_DOWNLOAD}"
    )
