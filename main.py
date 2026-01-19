import requests
import json
import os
from typing import List, Dict
from openai import OpenAI
from dotenv import load_dotenv

load_dotenv()

# Configuration
HN_API_BASE = "https://hacker-news.firebaseio.com/v0"
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "TA_CLE_API_ICI")
HISTORY_FILE = "classified/processed_posts.json"
MODEL_NAME = "gpt-5-mini"  # Le meilleur rapport qualité/prix actuel
TOP_N_STORIES = 30  # Nombre de posts à récupérer sur la frontpage

client = OpenAI(api_key=OPENAI_API_KEY)


class HNCategorizer:
    def __init__(self):
        self.history = self._load_history()

    def _load_history(self) -> Dict:
        if os.path.exists(HISTORY_FILE):
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        return {}

    def _save_history(self):
        with open(HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(self.history, f, indent=2)

    def fetch_top_stories(self, limit: int = 30) -> List[int]:
        """Récupère les IDs des top stories HN."""
        try:
            response = requests.get(f"{HN_API_BASE}/topstories.json")
            return response.json()[:limit]
        except Exception as e:
            print(f"Erreur API HN: {e}")
            return []

    def fetch_item_details(self, item_id: int) -> Dict:
        """Récupère les détails d'un post (Titre, URL, Score)."""
        # Si déjà en cache, on retourne direct (économie)
        if str(item_id) in self.history:
            return self.history[str(item_id)]

        try:
            response = requests.get(f"{HN_API_BASE}/item/{item_id}.json")
            return response.json()
        except Exception:
            return {}

    def analyze_batch(self, items: List[Dict]):
        """Envoie un lot de posts à l'IA pour classification."""

        # Filtrer uniquement ce qui n'a pas encore de catégorie
        to_analyze = [i for i in items if "ai_analysis" not in i]
        breakpoint()

        if not to_analyze:
            print("Rien de nouveau à analyser.")
            return

        print(f"🧠 Analyse IA de {len(to_analyze)} nouveaux posts...")

        # Préparation du prompt "Batch" pour économiser des tokens
        posts_list_text = "\n".join(
            [
                f"ID {item['id']}: Title: {item.get('title', '')} | URL: {item.get('url', 'No URL')}"
                for item in to_analyze
            ]
        )

        system_prompt = """
        Tu es un assistant pour un Fondateur de Startup Tech. Ta mission est de trier les news.
        Pour chaque post, analyse le titre et l'URL.
        
        Retourne un JSON strict au format : 
        {"results": [{"id": 123, "category": "TAG", "founder_score": 0-10, "reason": "court motif"}]}
        
        Les Catégories possibles sont :
        - BUSINESS_STRATEGY: VC, Marketing, Management, Post-mortems, IPO, Trends marché.
        - PRODUCT_LAUNCH: Show HN, Nouveaux outils SaaS, UX/UI.
        - DEEP_TECH: Code pur, update de frameworks, database internals, math/algo complexes.
        - POLITICS_SOCIETY: Lois, Politique, Privacy, Société, Environnement, Scandales.
        - OTHER: Science, Histoire, Faits divers.
        
        Le "founder_score" (0 à 10) indique si c'est actionable/utile pour un CEO. 
        (Ex: Politique = score bas souvent, Business Strategy = score haut).
        """

        try:
            completion = client.chat.completions.create(
                model=MODEL_NAME,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {
                        "role": "user",
                        "content": f"Classify these posts:\n{posts_list_text}",
                    },
                ],
                response_format={"type": "json_object"},
            )

            # Parsing de la réponse
            content = completion.choices[0].message.content
            predictions = json.loads(content).get("results", [])

            # Fusion des résultats avec l'historique
            for pred in predictions:
                post_id = str(pred["id"])
                original_item = next(
                    (x for x in to_analyze if str(x["id"]) == post_id), None
                )

                if original_item:
                    # On enrichit l'objet avec l'analyse IA
                    original_item["ai_analysis"] = pred
                    # On sauvegarde dans l'historique
                    self.history[post_id] = original_item

            self._save_history()

        except Exception as e:
            print(f"Erreur OpenAI: {e}")

    def display_founder_feed(self, ids: set[int] = None):
        """Affiche le résultat filtré dans la console."""
        print("\n" + "=" * 50)
        print("🚀 FEED SPÉCIAL FOUNDER (Trié par pertinence)")
        print("=" * 50 + "\n")

        # On récupère tout l'historique, on trie par score 'founder' décroissant
        all_posts = list(self.history.values())

        # On filtre pour éviter les bugs si l'IA a raté un champ
        valid_posts = [p for p in all_posts if "ai_analysis" in p and p["id"] in ids]

        # Tri : Score haut en premier
        sorted_posts = sorted(
            valid_posts, key=lambda x: x["ai_analysis"]["founder_score"], reverse=True
        )

        for post in sorted_posts[:20]:  # Affiche le top 20
            analysis = post["ai_analysis"]
            score = analysis["founder_score"]
            category = analysis["category"]

            # Masquer la politique si le score est bas (Optionnel)
            if category == "POLITICS_SOCIETY" and score < 7:
                continue

            # Code couleur simple pour le terminal
            icon = "⚪"
            if category == "BUSINESS_STRATEGY":
                icon = "💰"
            elif category == "PRODUCT_LAUNCH":
                icon = "🚀"
            elif category == "DEEP_TECH":
                icon = "🛠️"
            elif category == "POLITICS_SOCIETY":
                icon = "⚖️"

            print(f"{icon} [{score}/10] {post.get('title')}")
            print(f"   ↳ {category} | {analysis.get('reason')}")
            print(f"   🔗 {post.get('url', 'No URL')}\n")


# --- Exécution ---
if __name__ == "__main__":
    if OPENAI_API_KEY == "TA_CLE_API_ICI":
        print("⚠️  Erreur: Merci de mettre ta clé API OpenAI dans le script.")
    else:
        app = HNCategorizer()

        # 1. Récupérer les IDs
        print("Récupération des top stories...")
        ids = app.fetch_top_stories(TOP_N_STORIES)

        # 2. Récupérer les détails (Titre, URL)
        items = [app.fetch_item_details(i) for i in ids]

        # 3. Analyser par lots (Batch) via IA
        app.analyze_batch(items)

        # 4. Afficher le résultat
        app.display_founder_feed(ids=set(ids))
