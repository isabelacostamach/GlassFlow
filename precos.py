from decimal import Decimal as D

TIPOS = {
    "box": {
        "nome": "Box de banheiro",
        "preco_m2": D("700"),
        "altura_padrao": D("1.90"),
        "altura_max": D("1.90"),
    },
    "engenharia": {
        "nome": "Engenharia (janela, porta, box até o teto)",
        "preco_m2": D("1040"),
        "minimo": D("700"),
    },
    "sacada": {
        "nome": "Sacada",
        "preco_m2": D("2200"),
        "minimo": D("4000"),
    },
    "espelho": {
        "nome": "Espelho",
        "preco_m2": D("700"),
        "permite_bisote": True,
        "permite_cor": False,
    },
}

CORES = {
    "incolor": {"nome": "Incolor", "adicional": D("0")},
    "fume": {"nome": "Fumê", "adicional": D("0.25")},
    "verde": {"nome": "Verde", "adicional": D("0.25")},
}

ADICIONAL_BISOTE = D("0.25")
ACRESCIMOS = [D("0.10"), D("0.15")]
ACRESCIMO_PADRAO = D("0.10")
MINIMO_FINAL_SACADA = D("4000")
