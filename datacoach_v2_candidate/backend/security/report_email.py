"""SMTP delivery for complete, user-requested dataset reports."""

from __future__ import annotations

import os
import re
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import parseaddr


def _settings() -> dict[str, str | int | bool]:
    username = os.getenv("DATACOACH_SMTP_USERNAME", "").strip()
    password = os.getenv("DATACOACH_SMTP_PASSWORD", "")
    sender = os.getenv("DATACOACH_SMTP_FROM", "").strip() or username
    host = os.getenv("DATACOACH_SMTP_HOST", "").strip()
    try:
        port = int(os.getenv("DATACOACH_SMTP_PORT", "587"))
    except ValueError:
        port = 0
    starttls = os.getenv("DATACOACH_SMTP_STARTTLS", "true").strip().casefold() == "true"
    return {"host": host, "port": port, "username": username, "password": password,
            "sender": sender, "starttls": starttls}


def report_email_configured() -> bool:
    settings = _settings()
    sender = str(settings["sender"])
    _, parsed_sender = parseaddr(sender)
    return bool(
        settings["host"] and 0 < int(settings["port"]) < 65536 and parsed_sender
        and "@" in parsed_sender
        and (not settings["username"] or settings["password"])
    )


def send_report_email(recipient: str, subject: str, dataset_name: str, html: str, pdf_bytes: bytes) -> None:
    settings = _settings()
    if not report_email_configured():
        raise RuntimeError("L’envoi e-mail n’est pas configuré sur le serveur.")
    _, clean_recipient = parseaddr(recipient)
    if (not clean_recipient or clean_recipient != recipient.strip()
            or not re.fullmatch(r"[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+", clean_recipient)):
        raise ValueError("Adresse e-mail destinataire invalide.")
    if not html.lstrip().lower().startswith("<!doctype html"):
        raise ValueError("Le rapport HTML complet est manquant.")
    if len(html.encode("utf-8")) > 5_000_000:
        raise ValueError("Le rapport dépasse la taille maximale d’envoi de 5 Mo.")
    if not isinstance(pdf_bytes, bytes) or not pdf_bytes.startswith(b"%PDF-"):
        raise ValueError("Le rapport PDF complet n’a pas pu être généré.")
    if len(pdf_bytes) > 10_000_000:
        raise ValueError("Le rapport PDF dépasse la taille maximale d’envoi de 10 Mo.")
    if any(char in subject for char in "\r\n"):
        raise ValueError("Objet e-mail invalide.")

    message = EmailMessage()
    message["Subject"] = subject[:180]
    message["From"] = str(settings["sender"])
    message["To"] = clean_recipient
    message.set_content(
        f"Bonjour,\n\nLe rapport complet d’analyse du dataset « {dataset_name[:240]} » est joint à ce message au format PDF. Une version HTML est aussi disponible dans le corps du courriel.\n\nData Cleaner AI"
    )
    message.add_alternative(html, subtype="html")
    safe_name = re.sub(r"[^A-Za-z0-9_-]+", "-", dataset_name.rsplit(".", 1)[0]).strip("-") or "dataset"
    message.add_attachment(
        pdf_bytes, maintype="application", subtype="pdf",
        filename=f"{safe_name[:120]}-rapport.pdf",
    )

    smtp_class = smtplib.SMTP
    with smtp_class(str(settings["host"]), int(settings["port"]), timeout=25) as client:
        if settings["starttls"]:
            client.starttls(context=ssl.create_default_context())
        if settings["username"]:
            client.login(str(settings["username"]), str(settings["password"]))
        client.send_message(message)
