"""Chain movement records (WalletTransaction) with their trace — Control Center C2 / C8.

Every mint / transfer row says what it belongs to (the purchase, deal, transfer or position it
settled), the property, the units, the direction, the other wallet and the contract, so a chain
movement can be followed from the Control Center to the business record and back. tx_hash and
block stay exactly what the chain (or the explicit "offchain:<id>" marker) returned — nothing here
invents a chain value.
"""
from __future__ import annotations

from .models import WalletTransaction

OFFCHAIN_PREFIX = "offchain:"


def _contract_for(property_slug: str, tx_hash: str) -> str:
    if not property_slug or str(tx_hash or "").startswith(OFFCHAIN_PREFIX):
        return ""
    from apps.properties.models import TokenMetadata

    return (TokenMetadata.objects.filter(property__slug=property_slug)
            .values_list("deployed_contract_address", flat=True).first() or "")


def _source(source) -> tuple[str, str]:
    return (source._meta.label_lower, str(source.pk)) if source is not None else ("", "")


def log_mint(wallet, *, tx_hash, block, chain_id, amount, symbol, units, property_slug, source=None):
    st, sid = _source(source)
    return WalletTransaction.objects.create(
        wallet=wallet, tx_hash=tx_hash, tx_type="mint", amount=amount, token_symbol=symbol,
        status="confirmed", block_number=block, chain_id=chain_id,
        source_type=st, source_id=sid, property_slug=property_slug or "", units=units, direction="in",
        contract_address=_contract_for(property_slug, tx_hash),
    )


def log_transfer(from_wallet, to_wallet, *, tx_hash, block, chain_id, amount, symbol, units, property_slug,
                 source=None):
    """One row per side (sender "out", receiver "in"), each naming the other wallet."""
    st, sid = _source(source)
    contract = _contract_for(property_slug, tx_hash)
    rows = []
    for w, other, direction in ((from_wallet, to_wallet, "out"), (to_wallet, from_wallet, "in")):
        rows.append(WalletTransaction.objects.create(
            wallet=w, tx_hash=tx_hash, tx_type="transfer", amount=amount, token_symbol=symbol,
            status="confirmed", block_number=block, chain_id=chain_id,
            source_type=st, source_id=sid, property_slug=property_slug or "", units=units,
            direction=direction, counterparty=getattr(other, "wallet_address", "") or "",
            contract_address=contract,
        ))
    return rows
