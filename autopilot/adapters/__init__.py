"""Adapter registry: one module per official portal."""
from .armenia import ArmeniaAdapter
from .destinations import (AzerbaijanAdapter, DjiboutiAdapter, EthiopiaAdapter, KenyaAdapter, QatarA2Adapter,
                           SriLankaAdapter, ThailandAdapter)

REGISTRY = {a.id: a for a in (ArmeniaAdapter(), QatarA2Adapter(), AzerbaijanAdapter(), EthiopiaAdapter(),
                              DjiboutiAdapter(), SriLankaAdapter(), KenyaAdapter(), ThailandAdapter())}


def get_adapter(adapter_id: str):
    if adapter_id not in REGISTRY:
        raise KeyError(f"No adapter '{adapter_id}'. Available: {', '.join(REGISTRY)}")
    return REGISTRY[adapter_id]
