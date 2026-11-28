"""Subscriptions to actual in-play choices (6.1.3, 6.7.3, 6.2)."""
from functools import lru_cache
import re
import lab

# "choose", "chooses" or "chosen" naming a card in play, within one clause: "chosen character",
# "Chosen opposing character", "choose a location of yours", "each opponent chooses one of their
# characters", "up to 3 chosen characters and/or locations". Not "choose and discard a card",
# "chosen opponent", "chosen player's discard" or a card in a zone ("a character card"). An ability
# name is in capitals (Alien - True Believer's HE HAS BEEN CHOSEN), so it never matches.
_CARD_CHOICE=re.compile(r"\b[Cc]ho(?:ose|oses|sen)\b(?:(?!\b[Cc]ho(?:ose|oses|sen)\b)[^.:;•])*?"
                        r"\b(?:character|item|location)s?\b(?! cards?\b)")


@lru_cache(maxsize=None)
def text_chooses(text,activated=False):
    """Whether an ability's text makes a choice of a card in play.

    A card an effect picks while it resolves is a choice when the text calls it one, with
    "choose" or "chosen" (docs/RULES-DECISIONS.md section 17: 6.1.3.1 Example A, "chosen
    character" is a choice requirement; 6.7.3 and the glossary's "requirement" set a choice, "up
    to 2 chosen characters", against a selection, "a character"; 8.15.2, "Effects that don't
    require the player to choose"). Rule 1.7.3 says when choices are made, not which picks are
    choices. Pluto - Rescue Dog's "remove up to 3 damage from one of your characters"
    and Recovered Page's "under one of your characters or locations with Boost" select a card
    without choosing it. A rule can make a pick a choice whatever the text says: moving a
    character chooses the character and the location (4.7.1, 4.7.3.1, 4.7.4), which
    movement_rules records as chosen without asking this.

    Reminder text isn't rules text (1.1.7). An activated ability is written "[Cost] — [Effect]"
    (6.3.1), and its cost is paid before its effect resolves, so for one (`activated`) only the
    words after that first "—" count: a cost that chooses is costs.py's `cost_atom_chooses`
    (Lonely Grave's "Banish chosen character of yours" is chosen; its effect's "one of your
    characters or locations with Boost" is not). Any other ability keeps its whole text: a "—" in
    it, say inside a quoted "⟳ — …" ability it grants, ends no cost."""
    text=re.sub(r'\([^()]*\)','',text)
    if activated and '—' in text:
        text=text.split('—',1)[1]
    return bool(_CARD_CHOICE.search(text))


def compile_chosen(a):
    if a.get('type')!='triggered':
        return None
    import rules_catalog as rc
    text=re.sub(r'\s+\([^()]*\)','',lab.clean(a.get('effect','')))
    if text=='Whenever an opponent chooses this character for an action or ability, they choose and discard a card.':
        result=rc.effect('event',[{'op':'discard_player','side':'opponent','amount':1}])
        result['listen']={'events':['chosen'],'side':'opponent','self':True}
        return result
    if text=="Twice during your turn, whenever this character is chosen for an action or an item's ability, you may ready him.":
        result=rc.effect('event',[{'op':'self_op','operation':{'op':'ready'}}],True)
        result.update(limit=2,listen={'events':['chosen'],'side':'any','self':True,'during':'own',
                                      'choosing_source_types':['Action','Item']})
        return result
    return None
