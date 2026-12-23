"""Correspondances explicites et réversibles entre en-têtes et rôles métier."""
from .schema import normaliser, personnel

# Les synonymes ne confondent pas prix, montant total et encaissement.
ALIASES = {
    "montant_total": ("sales_amount", "total_sales", "montant_vente", "total_vente", "montant_ventes", "total_amount",
                      "chiffre_affaires", "revenue", "sales_revenue"),
    "produit": ("product", "product_name", "article", "nom_produit"),
    "id_commande": ("order_number","ordernumber","order_id","numero_commande"),
    "id_vente": ("sale_id","sales_id","numero_vente","num_vente"),
    "id_client": ("customer_id","client_id","code_client"),
    "mode_paiement": ("payment_method","methode_paiement","mode_de_paiement"),
    "categorie": ("productline","product_line","category", "product_category"),
    "date_vente": ("sale_date", "sales_date", "transaction_date", "date_transaction"),
    "quantite": ("quantityordered","quantity_ordered","ordered_quantity","quantity", "units_sold", "quantite_vendue", "qte", "qty", "qte_vendue"),
    "prix_unitaire": ("priceeach","price_each","unit_price", "prix_unite", "prix_unit", "prix_u", "pu"),
    "cout_total": ("total_cost", "cout_vente_total", "cout_total_vente"),
    "stock": ("inventory_quantity", "stock_quantity", "quantite_stock", "stock_disponible"),
    "statut": ("status",),
    "montant_paye": ("paid_amount", "payment_amount"),
    "statut_paiement": ("payment_status",),
    "montant_commande": ("order_amount", "order_total"),
    "statut_commande": ("order_status",),
    "date_commande": ("order_date","orderdate"),
    "date_inscription": ("registration_date", "signup_date"),
    "ville": ("city",),
    "production": ("production_quantity", "units_produced", "quantite_produite"),
    "defauts": ("defective_units", "unites_non_conformes", "nombre_defauts"),
    "machine": ("machine_name", "equipment"),
    "consommation_kwh": ("energy_kwh", "energy_consumption_kwh"),
    "site": ("site_name", "plant"),
}
ROLES = set(ALIASES)
ROLES.update({"id_vente", "id_client", "id_produit", "id_commande", "id_paiement",
              "date_paiement", "date_mesure", "region", "canal", "atelier",
              "mesure", "groupe", "cible_minimale", "cible_maximale"})

def synonymes_role(role, synonymes, source):
    if source in synonymes:
        return True
    if role not in {"montant_total","prix_unitaire","cout_total","montant_paye","montant_commande"}:
        return False
    suffixes = ("_fcfa","_xof","_xaf","_eur","_usd")
    return any(source.endswith(suffixe) and source[:-len(suffixe)] in (role,*synonymes)
               for suffixe in suffixes)

def correspondances(colonnes, corrections=None):
    """Seuls les synonymes exacts et non ambigus sont appliqués automatiquement."""
    corrections = corrections or {}
    colonnes = list(colonnes)
    for source, role in corrections.items():
        if source not in colonnes or role not in ROLES:
            raise ValueError("Correspondance inconnue : utilisez une colonne et un rôle proposés.")
        if personnel(source) and not role.startswith("id_"):
            raise ValueError("Une colonne personnelle ne peut pas devenir une mesure métier.")
    proposition = {}
    for role, synonymes in ALIASES.items():
        candidats = [c for c in colonnes if synonymes_role(role,synonymes,c) and c not in corrections]
        if role not in colonnes and len(candidats) == 1:
            proposition[candidats[0]] = role
    # Le libellé sales seul peut tout aussi bien décrire un volume.
    roles = {corrections.get(c,proposition.get(c,c)) for c in colonnes}
    if ("sales" in roles and "sales" not in corrections and "montant_total" not in roles
            and {"quantite","prix_unitaire"} <= roles and roles & {"produit","categorie","date_commande"}):
        proposition["sales"] = "montant_total"
    proposition.update(corrections)
    finaux = [proposition.get(c, c) for c in colonnes]
    if len(finaux) != len(set(finaux)):
        raise ValueError("Deux colonnes correspondent au même rôle. Corrigez le mapping.")
    return proposition

def decrire(colonnes, mapping):
    return [{"source": c, "role": mapping.get(c, c),
             "origine": "correspondance" if c in mapping else "en-tête source"}
            for c in colonnes]
