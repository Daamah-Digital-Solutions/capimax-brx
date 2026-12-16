"""The beneficiary's certificate of designation: one page per person in the holder's register,
the same content as Capimax PropShare's (who designated whom, as what, the person's identity
document, share, coverage and transfer condition, the certificate number and its version, how a
claim is made), drawn in the Capimax BRX document design (apps/reports/brand.py, like the ownership
certificate).

It records a designation, not ownership: the holder may change the register afterwards, so the
certificate carries the record's version and says that the register at the time of a claim
prevails. The person's name and document number are printed in Latin letters, as on their passport.
"""
from __future__ import annotations

from apps.certificates.pdf import _panel_pair
from apps.reports.brand import CONTENT_W, CX, GREEN_D, INK, LEFT, MUTED, RIGHT, Doc, divider, draw, fit_centred, \
    mbox, mx, qr_image, wrap
from apps.reports.doc_lang import tr

DISCLAIMER = (
    "This certificate records a designation made by the account holder in the Capimax BRX beneficiary register, "
    "as it stood on the issue date. The holder may change or withdraw it at any time: the register at the time "
    "of a claim prevails. It is not a will, not a transferable instrument and not evidence of ownership. Any "
    "transfer is made only after Capimax BRX has verified a claim, and is subject to the platform's terms and "
    "to applicable law.")


def render(*, beneficiary: str, holder: str, role: str, designation: str, relationship: str, id_type: str,
           id_number: str, allocation: str, coverage: str, condition: str, email: str, certificate_no: str,
           issued: str, version: int, claim_url: str, claim_site: str) -> bytes:
    d = Doc(
        title="Certificate of Designation",
        ref=certificate_no,
        subtitle=f"{role} - Capimax BRX Beneficiary Register",
    )
    c = d.c

    # --- the statement -------------------------------------------------------- #
    y = d.y - 4
    draw(c, CX, y, tr("This is to certify that"), "Helvetica-Oblique", 10.5, MUTED, "center")
    fit_centred(c, CX, y - 28, beneficiary, "Helvetica-Bold", 22, CONTENT_W - 40, INK)
    divider(c, CX, y - 42, 120)
    draw(c, CX, y - 62, tr("has been designated by the account holder"), "Helvetica", 10.5, INK, "center")
    fit_centred(c, CX, y - 80, holder, "Helvetica-Bold", 13, CONTENT_W - 60, GREEN_D)
    yy = y - 97
    for ln in wrap(tr(designation), "Helvetica", 10.5, CONTENT_W - 60):
        draw(c, CX, yy, ln, "Helvetica", 10.5, INK, "center")
        yy -= 15
    draw(c, CX, yy, tr("as recorded in the Capimax BRX beneficiary register."), "Helvetica", 10.5, INK, "center")
    top = yy - 22

    # --- the person's details as recorded ------------------------------------- #
    gap = 12
    w = (CONTENT_W - gap) / 2
    y = _panel_pair(d, top, w, gap, ("The person", [
        ("Relationship to the holder", relationship),
        ("Designated as", role),
        ("Identity document", id_type),
        ("Document number", id_number),
        ("Email on record", email),
    ]), ("The designation", [
        ("Allocation", allocation),
        ("Coverage recorded", coverage, 3),
        ("Transfer condition", condition),
        ("Certificate number", certificate_no),
        ("Issued", f"{issued}  -  {tr('Version')} {version}"),
    ])) - 18

    # --- how a claim is made, with the claim page as a QR code ---------------- #
    qr_size = 84
    c.drawImage(qr_image(claim_url), mbox(RIGHT - qr_size, qr_size), y - qr_size, width=qr_size, height=qr_size,
                mask="auto")
    draw(c, LEFT + 4, y - 10, tr("How a claim is made").upper(), "Helvetica-Bold", 8, GREEN_D)
    how = tr("The person named above presents this certificate together with their own identity document at "
             "{site}. After verification, the assets allocated to them are transferred to their own Capimax BRX "
             "account. The holder's account, password and records are never handed over.").replace("{site}",
                                                                                                    claim_site)
    yy = y - 26
    for ln in wrap(how, "Helvetica", 8.6, CONTENT_W - qr_size - 24):
        draw(c, LEFT + 4, yy, ln, "Helvetica", 8.6, INK)
        yy -= 12
    yy = min(yy, y - qr_size - 6)

    # --- what this certificate is, and is not ---------------------------------------- #
    yy -= 14
    for ln in wrap(tr(DISCLAIMER), "Helvetica", 7.6, CONTENT_W):
        draw(c, LEFT + 4, yy, ln, "Helvetica", 7.6, MUTED)
        yy -= 10.5

    # --- signature -------------------------------------------------------------- #
    sig_y = 150
    c.setStrokeColor(INK)
    c.setLineWidth(0.6)
    c.line(mx(LEFT), sig_y, mx(LEFT + 190), sig_y)
    draw(c, LEFT, sig_y - 12, "Capimax BRX", "Helvetica-Bold", 8.6, INK)
    draw(c, LEFT, sig_y - 23, tr("Issued from the platform's beneficiary register"), "Helvetica", 7.4, MUTED)
    return d.finish()
