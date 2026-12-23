"""Convertit le DOM statique en arbre de test, sans bibliothèque supplémentaire."""
from html.parser import HTMLParser
from pathlib import Path
import json

class Arbre(HTMLParser):
    def __init__(self):
        super().__init__()
        self.racine = {"tag":"document","attrs":{},"children":[]}
        self.pile = [self.racine]

    def handle_starttag(self, tag, attrs):
        noeud = {"tag":tag,"attrs":dict(attrs),"children":[]}
        self.pile[-1]["children"].append(noeud)
        if tag not in {"meta","link","input","br","img","hr","area","source","wbr"}:
            self.pile.append(noeud)

    def handle_endtag(self, tag):
        for i in range(len(self.pile)-1,0,-1):
            if self.pile[i]["tag"]==tag:
                del self.pile[i:]
                break

    def handle_data(self, data):
        self.pile[-1]["children"].append(data)

if __name__=="__main__":
    arbre=Arbre()
    chemin=Path(__file__).resolve().parents[1]/"static/index.html"
    arbre.feed(chemin.read_text(encoding="utf-8"))
    print(json.dumps(arbre.racine,ensure_ascii=False))
