# Ink & Lore

The user's aesthetic source is
`/Users/alexhevier/Downloads/brain/output/aesthetic-archive/personal-aesthetic-guide.txt`. Sections 4.5,
5.8, and 6.6 explicitly translate the collection into useful hierarchy, focused
tasks, deliberate typography, and selective atmosphere rather than faux wood.
Phthalo green is an explicitly named preference; this interface's particular
green is a design proposal, not a claimed user-approved swatch.

Applied skill: `/Users/alexhevier/.agents/skills/design-taste-frontend/SKILL.md`.
This is a product UI, so its typography, brief inference, audit, responsive,
accessibility, and anti-template guidance applies; marketing-page composition,
hero animation, and section requirements do not determine the game layout.

## Audit and direction

The previous UI had a purple/navy field, Fraunces display type, nested media
query overrides, very small landscape tokens, and a raw deck-list field. Keep
the name, original play controls, legal-action interface, inspection, undo, and
hidden-information boundary. Replace the styling with one coherent system and
add the requested deck-library navigation. Existing routes remain stable.

The direction is a literary game table with deep blue-green shadows, a lighter
green playing field, warm pale text, and brass for actionable decisions. Actual
card art supplies visual detail. System sans text remains readable at small
sizes; Iowan/Palatino/Georgia display type suits the storybook subject and the
archive's historically aware, bookish references. No font-network dependency.
Design variance 5, motion intensity 3, visual density 6: quiet framing around a
necessarily dense playing surface. Motion respects reduced-motion settings.

## Layouts and behavior

- Portrait: opponent, board, own resources, horizontal hand, contextual actions,
  persistent turn controls. Short phones use compact tokens with hold-to-read.
- Landscape phone: player resources in a left rail, board in the center, hand
  below; selected-card actions and turn controls in a right rail. Safe-area
  insets protect controls around notches and home indicators.
- Deck builder: card catalog and deck list side by side on wide screens and
  landscape phones. Portrait phones use an explicit full-height deck-list pane
  with a close/back control. Filters and the catalog scroll independently.
- Card art opens rules text. Dedicated plus/minus controls edit quantities and
  stay separate from inspection. Four-copy limits are enforced while editing;
  short or three-color lists may remain saved drafts with clear legality text.
- The curve describes the user's current deck. It offers no recommended curve,
  preferred cards, archetype templates, or strategy guidance to any learner.

## Persistence and authority

Decks autosave in browser storage for this site. Export/import moves a list to
another device. Game sessions remain on the existing server. A generated public
card catalog is bundled with the static client to avoid restarting active games;
it contains public printed fields and image URLs only. The server validates a
deck again before opening a game and remains the authority for every move.
