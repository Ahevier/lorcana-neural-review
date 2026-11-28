"""Physical card identity without changing the public card-definition string API."""
class CardRef(str):
    def __new__(cls,definition,instance,stay=0):
        value=str.__new__(cls,definition)
        value.instance=instance
        # The card's discard stay: how many times this physical card has entered a discard
        # (engine._to_discard advances it). A card that leaves a discard and comes back is a new
        # card there (7.1.6), so "that card" / "this card" in a discard names one stay of the card,
        # (instance, stay): once the card has changed zones, the part of the effect checking that
        # zone for it fails, though the same physical card is back (6.1.11.1).
        value.stay=stay
        return value

    def __reduce__(self):
        return (CardRef,(str(self),self.instance,self.stay))


def discard_stay(state,card):
    """The discard stay that a "that card" reference made now names: the card's current stay if it
    is in a discard, else its next one (a banished character's card is on its way to the discard
    when its event fires). None for a card without physical identity."""
    instance=getattr(card,'instance',None)
    if instance is None:
        return None
    for p in state.players:
        for c in p.discard:
            if getattr(c,'instance',None)==instance:
                return getattr(c,'stay',0)
    return getattr(card,'stay',0)+1


def same_stay(card,instance,stay=None):
    """`card` is the physical card `instance`, in the discard stay `stay` when the reference
    recorded one (7.1.6, 6.1.11.1). A reference without a stay matches the physical card."""
    return getattr(card,'instance',None)==instance and (stay is None or getattr(card,'stay',0)==stay)


def physical_cards(state):
    result=[]
    for p in state.players:
        result.extend(p.deck+p.hand+p.discard+p.inkwell)
        for b in p.board:
            result.append(b.card)
            result.extend(u['card'] for u in b.under)
    result.extend(e['card'] for e in state.limbo)
    result.extend(e['card'] for e in state.action_queue if 'card' in e)
    if state.resolving_card:
        result.append(state.resolving_card[1])
    return result
