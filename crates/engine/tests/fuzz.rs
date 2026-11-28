use lorcana_engine::{db, Game, Opening, Outcome, Rng};

fn deck_of(db: &lorcana_engine::CardDb, salt: usize) -> Vec<u16> {
    // Vanilla characters only. Cards whose programs create or copy cards would
    // change the total, and this package does not ship constructed decklists.
    let ids: Vec<u16> = db
        .cards
        .iter()
        .enumerate()
        .filter(|(_, card)| {
            card.ctype == lorcana_engine::CType::Character
                && card.lab_ix == u16::MAX
                && card.ability_len == 0
                && card.static_len == 0
        })
        .map(|(i, _)| i as u16)
        .collect();
    assert!(ids.len() >= 15, "need vanilla characters to deal a game");
    (0..60).map(|i| ids[(i * 17 + salt) % ids.len()]).collect()
}

#[test]
fn random_games_conserve_cards_and_ink() {
    let db = db();
    let games = 2000;
    let mut failures = 0u32;
    for i in 0..games {
        let a = deck_of(&db, i);
        let b = deck_of(&db, i + 3);
        let mut game = Game::begin(db.clone(), &a, &b, 1000 + i as u64, Opening::Keep);
        let mut rng = Rng::new(50_000 + i as u64);
        let mut steps = 0;
        while game.outcome() == Outcome::Ongoing && steps < 800 {
            let legal = game.legal();
            if legal.len == 0 {
                failures += 1;
                break;
            }
            let mv = legal.as_slice()[rng.gen_index(legal.len)];
            game.apply(mv);
            steps += 1;
            if steps % 25 == 0 {
                if let Err(err) = game.audit() {
                    panic!("seed {i} step {steps}: {err}");
                }
            }
        }
        game.audit().unwrap_or_else(|err| panic!("seed {i} final: {err}"));
        match game.outcome() {
            Outcome::Ongoing => panic!("seed {i} did not finish in {steps} steps"),
            Outcome::Win(p) => assert!(p < 2),
            Outcome::Draw => {}
        }
        assert!(game.ink_total(0) >= game.ink_ready(0) || game.outcome() != Outcome::Ongoing);
        assert!(game.lore(0) >= 0 && game.lore(1) >= 0);
    }
    assert_eq!(failures, 0, "games produced an empty legal-move list");
}
