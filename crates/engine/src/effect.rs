//! Composable effect IR. Card text compiles into these instructions; the
//! interpreter in the rules engine is the only thing that runs them.

pub const KW_BODYGUARD: u16 = 1 << 0;
pub const KW_EVASIVE: u16 = 1 << 1;
pub const KW_RECKLESS: u16 = 1 << 2;
pub const KW_RUSH: u16 = 1 << 3;
pub const KW_WARD: u16 = 1 << 4;
pub const KW_SUPPORT: u16 = 1 << 5;
pub const KW_VANISH: u16 = 1 << 6;
pub const KW_ALERT: u16 = 1 << 7;
pub const KW_ADVENTUROUS: u16 = 1 << 8;
pub const KW_VOICELESS: u16 = 1 << 9;
/// The Singer keyword's bit in keyword tests (lab.rs `kw_flag`; 1 << 10 and 1 << 11 are Challenger
/// and Resist). Also kept among a permanent's granted keywords for Singer gained without a number
/// (Ancestral Guitar: "Chosen character gains Singer …"), which the on/off flags above can't hold.
pub const KW_SINGER_BIT: u16 = 1 << 12;

pub const INK_AMBER: u8 = 1 << 0;
pub const INK_AMETHYST: u8 = 1 << 1;
pub const INK_EMERALD: u8 = 1 << 2;
pub const INK_RUBY: u8 = 1 << 3;
pub const INK_SAPPHIRE: u8 = 1 << 4;
pub const INK_STEEL: u8 = 1 << 5;

#[derive(serde::Serialize, Clone, Copy, Debug, PartialEq, Eq)]
pub enum CType {
    Character,
    Action,
    Item,
    Location,
}

#[derive(serde::Serialize, Clone, Copy, Debug, PartialEq, Eq)]
pub enum ShiftKind {
    None,
    Name,
    Class,
    Universal,
    Duo,
    Combo,
    Temporary,
    TemporaryClass,
    Potato,
}

#[derive(serde::Serialize, Clone, Copy, Debug)]
pub struct Keywords {
    pub flags: u16,
    pub challenger: i8,
    pub resist: i8,
    pub singer: i8,
    pub sing_together: i8,
    pub boost: i8,
    pub shift: ShiftKind,
    pub shift_cost: u8,
    pub shift_class: u16,
    /// Ink drops the Shift removes besides its ink cost (shift_rules.py `required_drops`;
    /// Baymax - Amped Up: "Shift: Remove 2 ink drops").
    pub shift_drops: u8,
    /// The Shift is a `shift_mode` static, Python's own move kind `shift_variant`
    /// (shift_rules.py `variant_shift_actions`), not the numeric Shift keyword.
    pub shift_variant: bool,
}

impl Default for Keywords {
    fn default() -> Self {
        Self {
            flags: 0,
            challenger: 0,
            resist: 0,
            singer: 0,
            sing_together: -1,
            boost: -1,
            shift: ShiftKind::None,
            shift_cost: 0,
            shift_class: 0,
            shift_drops: 0,
            shift_variant: false,
        }
    }
}

#[derive(serde::Serialize, Clone, Copy, Debug, PartialEq, Eq)]
pub enum Trigger {
    Spell,
    Activated,
    OnPlay,
    OnQuest,
    OnBanish,
    OnBanishInChallenge,
    OnChallengedAndBanished,
    OnLeave,
    OnBanishOther,
    OnYourOtherBanishedInChallenge,
    StartTurn,
    EndTurn,
    OnSing,
    /// Another character you played.
    OnPlayCharacter,
    OnPlayItem,
    OnPlaySong,
    /// This character is challenging.
    OnChallenge,
    /// This character is being challenged.
    OnChallenged,
    /// One of your other characters quests.
    OnAllyQuest,
}

#[derive(serde::Serialize, Clone, Copy, Debug, PartialEq, Eq)]
pub enum Cost {
    None,
    Exert,
    Ink(u8),
    ExertInk(u8),
    BanishSelf,
    BanishSelfInk(u8),
}

#[derive(serde::Serialize, Clone, Copy, Debug, PartialEq, Eq)]
pub enum Who {
    Controller,
    Opponent,
    Each,
}

#[derive(serde::Serialize, Clone, Copy, Debug, PartialEq, Eq)]
pub enum Stat {
    Strength,
    Willpower,
    Lore,
}

#[derive(serde::Serialize, Clone, Copy, Debug, PartialEq, Eq)]
pub enum Dur {
    ThisTurn,
    UntilYourNextStart,
    TheirNextTurn,
}

#[derive(serde::Serialize, Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum Kind {
    Any,
    Character,
    Item,
    Action,
    Song,
    Location,
}

#[derive(serde::Serialize, Clone, Copy, Debug, PartialEq, Eq)]
pub enum KwGrant {
    Rush,
    Evasive,
    Ward,
    Bodyguard,
    Support,
    Reckless,
    Alert,
    Adventurous,
    Challenger(i8),
    Resist(i8),
    Singer(i8),
}

#[derive(serde::Serialize, Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub struct Filt {
    pub types: u8,
    pub side: u8,
    pub flags: u8,
    pub max_cost: u8,
    pub min_str: i8,
    pub class_id: u16,
}

pub const TYPE_CHAR: u8 = 1;
pub const TYPE_ITEM: u8 = 2;
pub const TYPE_LOC: u8 = 4;
pub const SIDE_ANY: u8 = 0;
pub const SIDE_YOURS: u8 = 1;
pub const SIDE_OPP: u8 = 2;
pub const F_DAMAGED: u8 = 1;
pub const F_OTHER: u8 = 2;
pub const F_EXERTED: u8 = 4;
pub const F_READY: u8 = 8;
pub const F_SELF: u8 = 16;
/// The pick is a choice an opposing "must choose this character if able" rule constrains (John
/// Smith - Undaunted Protector; target_rules.py `filter_required_targets`): Support's.
pub const F_REQUIRED: u8 = 32;

impl Filt {
    pub const fn chars() -> Self {
        Self {
            types: TYPE_CHAR,
            side: SIDE_ANY,
            flags: 0,
            max_cost: 255,
            min_str: -1,
            class_id: 0,
        }
    }

    pub const fn opposing_chars() -> Self {
        Self {
            side: SIDE_OPP,
            ..Self::chars()
        }
    }

    pub const fn your_chars() -> Self {
        Self {
            side: SIDE_YOURS,
            ..Self::chars()
        }
    }
}

#[derive(serde::Serialize, Clone, Copy, Debug, PartialEq, Eq)]
pub enum Cond {
    OtherCharsAtLeast(u8),
    InkwellAtLeast(u8),
    HandAtLeast(u8),
    NoDamageOnSource,
    DamageAtLeast(u8),
    SourceAtLocation,
    ControllerHasItem,
    NamedCharInPlay(u16),
    FirstTurnAndNotStarting,
    OpponentHasMoreCards,
}

#[derive(serde::Serialize, Clone, Copy, Debug, PartialEq, Eq)]
pub enum StaticFx {
    Voiceless,
    CantChallenge,
    CanChallengeReady,
    EvasiveOnYourTurn,
    GrantClassEvasiveOnYourTurn(u16),
    DiscountClass(u8, u16),
    DiscountNamed(u8, u16),
    DiscountSelfIfNamed(u8, u16),
    DiscountSelfFirstTurn(u8),
    StatAdd(Stat, i8),
    StatPerOtherClass(Stat, i8, u16),
    StatPerHand(Stat, i8),
    StatPerUnder(Stat, i8),
    StatWhileNoDamage(Stat, i8),
    StatWhileDamageAtLeast(Stat, i8, u8),
    StatWhileInkwell(Stat, i8, u8),
    StatWhileAtLocation(Stat, i8),
    GrantWhileAnotherChar(KwGrant),
    GrantOthers(KwGrant),
    GrantYourClass(KwGrant, u16),
    ExtraInk,
    OppCantQuestWhileExerted,
    CantBeChallengedWhileItem,
    CantReadyIfHand(u8),
    HereStat(Stat, i8),
    ResistWhileNoDamage(i8),
    /// Bonus while this permanent has at least one card under it.
    StatWhileUnder(Stat, i8),
    ResistWhileUnder(i8),
    EvasiveWhileUnder,
    WardWhileUnder,
    /// Bonus while any of your characters or locations has a card under it.
    StatWhileTeamHasUnder(Stat, i8),
    WardWhileTeamHasUnder,
    /// Your exerted Reckless characters may exert to gain 1 lore.
    RecklessExertForLore,
}

/// One step of a compiled ability. Every variant is `Copy` so the interpreter
/// never allocates while a game is running.
#[derive(serde::Serialize, Clone, Copy, Debug, PartialEq, Eq)]
pub enum Instr {
    Draw(Who, u8),
    GainLore(Who, i8),
    DealChosen(u8, Filt),
    DealEach(u8, Filt),
    BanishChosen(Filt),
    BanishEach(Filt),
    ExertChosen(Filt),
    ExertUpTo(u8, Filt),
    ReadyChosen(Filt),
    ReadyEach(Filt),
    HealChosen(u8, Filt),
    HealEach(u8, Filt),
    BuffChosen(Stat, i8, Dur, Filt),
    BuffEach(Stat, i8, Dur, Filt),
    GrantChosen(KwGrant, Dur, Filt),
    BounceChosen(Filt),
    InkwellChosen(Filt, bool),
    InkwellSelf(bool),
    TopInkwell { exerted: bool },
    InkHandAny,
    DiscardChosen(Who, u8),
    DiscardHandDraw(u8),
    LookReveal { n: u8, kind: Kind },
    LookPickHand { n: u8 },
    ChooseTop { n: u8 },
    ReturnDiscard(Kind),
    NextDiscount { amt: u8, kind: Kind },
    PlayFree { max_cost: u8 },
    MarkCantQuest,
    MarkCantReady,
    MarkCantQuestNext,
    DamageYoursThenOther { n: u8 },
    Support,
    BanishSelfOrBounceAnother,
    Optional { else_ip: u16 },
    If { cond: Cond, else_ip: u16 },
    ChooseBranch { else_ip: u16 },
    Goto(u16),
    /// Ink drop counters the player can spend as ink.
    GainDrops(u8),
    /// Top of your deck into your discard.
    Mill(u8),
    /// Damage counters, not affected by Resist.
    PutDamageChosen(u8, Filt),
    PutDamageEach(u8, Filt),
    BanishSelf,
    ExertAllInk,
    /// Chosen character goes to the bottom of its owner's deck.
    BottomChosen(Filt),
    /// Look at the top card. If it matches, put it into your hand. Otherwise the bottom.
    RevealKeep { kind: Kind },
    /// Look at N cards. Choose one to leave on top. The rest go to the bottom.
    LookTopRestBottom { n: u8 },
    /// Opponent chooses one of their ready characters and exerts it.
    OpponentExerts,
    /// Opponent chooses and discards a card.
    OpponentDiscards,
    MarkCantChallenge,
}

#[derive(serde::Serialize, Clone, Debug)]
pub struct AbilitySpec {
    pub trigger: Trigger,
    pub cost: Cost,
    pub ops: Vec<Instr>,
    pub once: bool,
}

impl AbilitySpec {
    pub fn new(trigger: Trigger, cost: Cost, ops: Vec<Instr>) -> Self {
        Self {
            trigger,
            cost,
            ops,
            once: false,
        }
    }

    pub fn once(mut self) -> Self {
        self.once = true;
        self
    }
}
