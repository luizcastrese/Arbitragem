"""Consultas documentais do piloto de saída de imóvel residencial."""

from typing import Dict, Optional

from app.domain.frameworks import RENTAL_EXIT


def rental_queries(manifest: Optional[Dict]) -> Dict[str, str]:
    if ((manifest or {}).get("framework") or {}).get("id") != RENTAL_EXIT:
        return {}
    return {
        "penalty": "contrato de locação prazo multa proporcional dispensa aviso de transferência",
        "condition": "entrega de chaves vistoria de entrada e saída ressalvas desgaste normal",
        "repairs": "reparos danos contestação orçamento recibo",
        "deposit": "caução depósito extrato poupança rendimentos devolução",
        "charges": "aluguel final condomínio despesas extraordinárias IPTU contas pagamentos",
    }
