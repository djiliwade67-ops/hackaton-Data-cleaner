"""Synonymes de statut explicites (pas d'interprétation de texte libre)."""
from .schema import normaliser
import pandas as pd

PAIEMENT = {"paid":"paye", "pending":"en attente", "failed":"echec",
            "unpaid":"impaye", "cancelled":"annule", "canceled":"annule",
            "refunded":"rembourse"}
COMMANDE = {"delivered":"livree","livre":"livree","pending":"en attente",
            "processing":"en cours","shipped":"expediee","expedie":"expediee",
            "cancelled":"annulee","canceled":"annulee","annule":"annulee",
            "returned":"retournee"}
STOCK = {"out of stock":"rupture","in stock":"disponible"}

def harmoniser(valeur,colonne):
    if pd.isna(valeur):
        return pd.NA
    texte = normaliser(valeur).replace("_"," ")
    table = PAIEMENT if colonne=="statut_paiement" else COMMANDE if colonne=="statut_commande" else STOCK
    return table.get(texte,texte)
