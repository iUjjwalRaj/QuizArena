/** Original QuizUp-style topic illustrations, avatars, lightning bolt, and audio/UI icons. */

const TOPIC_SVGS = {
  "computer-science": `<svg width="56" height="56" viewBox="0 0 64 64" fill="none" aria-hidden="true">
    <rect x="10" y="12" width="44" height="30" rx="4" fill="#FFFFFF" fill-opacity="0.22" stroke="#FFFFFF" stroke-width="3"/>
    <path d="M22 48h20M32 42v6" stroke="#FFFFFF" stroke-width="3" stroke-linecap="round"/>
    <path d="M23 23l-5 4 5 4M41 23l5 4-5 4M34.5 21l-5 12" stroke="#FFFFFF" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>
  </svg>`,
  "world-history": `<svg width="56" height="56" viewBox="0 0 64 64" fill="none" aria-hidden="true">
    <path d="M12 24L32 12L52 24H12Z" fill="#FFFFFF" fill-opacity="0.24" stroke="#FFFFFF" stroke-width="3" stroke-linejoin="round"/>
    <path d="M18 24V46M27 24V46M37 24V46M46 24V46" stroke="#FFFFFF" stroke-width="3.2" stroke-linecap="round"/>
    <path d="M10 48H54M14 53H50" stroke="#FFFFFF" stroke-width="3" stroke-linecap="round"/>
  </svg>`,
  "geography": `<svg width="56" height="56" viewBox="0 0 64 64" fill="none" aria-hidden="true">
    <circle cx="32" cy="32" r="20" fill="#FFFFFF" fill-opacity="0.2" stroke="#FFFFFF" stroke-width="3"/>
    <ellipse cx="32" cy="32" rx="9" ry="20" stroke="#FFFFFF" stroke-width="2.8"/>
    <path d="M13 25H51M13 39H51M12 32H52" stroke="#FFFFFF" stroke-width="2.8" stroke-linecap="round"/>
  </svg>`,
  "india": `<svg width="56" height="56" viewBox="0 0 64 64" fill="none" aria-hidden="true">
    <path d="M14 50H50" stroke="#FFFFFF" stroke-width="3" stroke-linecap="round"/>
    <path d="M20 50V33C20 26 26 20 32 16C38 20 44 26 44 33V50" fill="#FFFFFF" fill-opacity="0.22" stroke="#FFFFFF" stroke-width="3" stroke-linejoin="round"/>
    <path d="M32 11V16" stroke="#FFFFFF" stroke-width="3" stroke-linecap="round"/>
    <path d="M27 50V39C27 36 29.2 34 32 34C34.8 34 37 36 37 39V50" fill="#FFFFFF"/>
    <path d="M14 34V50M50 34V50" stroke="#FFFFFF" stroke-width="3" stroke-linecap="round"/>
  </svg>`,
  "japan": `<svg width="56" height="56" viewBox="0 0 64 64" fill="none" aria-hidden="true">
    <path d="M10 18C18 21 46 21 54 18" stroke="#FFFFFF" stroke-width="4" stroke-linecap="round"/>
    <path d="M15 27H49" stroke="#FFFFFF" stroke-width="3.2" stroke-linecap="round"/>
    <path d="M20 19V51M44 19V51M32 19V27" stroke="#FFFFFF" stroke-width="3.6" stroke-linecap="round"/>
    <circle cx="32" cy="40" r="6" fill="#FFFFFF" fill-opacity="0.28"/>
  </svg>`,
  "russia": `<svg width="56" height="56" viewBox="0 0 64 64" fill="none" aria-hidden="true">
    <path d="M32 10C25 18 22 23 22 28C22 33.5 26.5 37 32 37C37.5 37 42 33.5 42 28C42 23 39 18 32 10Z" fill="#FFFFFF" fill-opacity="0.24" stroke="#FFFFFF" stroke-width="3" stroke-linejoin="round"/>
    <rect x="20" y="37" width="24" height="14" rx="2" stroke="#FFFFFF" stroke-width="3"/>
    <path d="M14 51H50" stroke="#FFFFFF" stroke-width="3" stroke-linecap="round"/>
  </svg>`,
};

const TOPIC_COLOR_MAP = {
  "computer-science": "#2596BE",
  "world-history": "#D47A34",
  "geography": "#1B9E6E",
  "india": "#E06246",
  "japan": "#CC4962",
  "russia": "#5A6FA8",
};

const AVATAR_SVGS = {
  compass: `<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><polygon points="15.5,8.5 13.5,13.5 8.5,15.5 10.5,10.5"/></svg>`,
  owl: `<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 9a6 6 0 0 1 12 0v6a6 6 0 0 1-12 0V9z"/><circle cx="9.5" cy="10" r="1.3"/><circle cx="14.5" cy="10" r="1.3"/><path d="M11 13l1 1.5L13 13"/></svg>`,
  fox: `<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 5l4 4h6l4-4v9l-7 6-7-6V5z"/><circle cx="9.5" cy="12" r="1"/><circle cx="14.5" cy="12" r="1"/></svg>`,
  bolt: `<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="13 2 4 14 11 14 10 22 20 10 13 10"/></svg>`,
  crest: `<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3l7 3v6c0 4.5-3 7.8-7 9-4-1.2-7-4.5-7-9V6l7-3z"/><path d="M9 12l2 2 4-4"/></svg>`,
  lotus: `<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 5c2.2 3 2.5 6 0 9-2.5-3-2.2-6 0-9z"/><path d="M6 10c2.8.5 5 2.5 6 5-3-.2-5.2-2-6-5z"/><path d="M18 10c-2.8.5-5 2.5-6 5 3-.2 5.2-2 6-5z"/><path d="M4 17c2.5 1.5 5.5 2 8 2s5.5-.5 8-2"/></svg>`,
  prism: `<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="12 4 20 18 4 18"/><path d="M12 4v14"/></svg>`,
  wave: `<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 10c2.5-2.5 4.5-2.5 7 0s4.5 2.5 7 0 2.5-1.5 4-1"/><path d="M3 15c2.5-2.5 4.5-2.5 7 0s4.5 2.5 7 0 2.5-1.5 4-1"/></svg>`,
};

const UI_SVGS = {
  brand: `<svg width="26" height="26" viewBox="0 0 32 32" fill="none" aria-hidden="true"><circle cx="16" cy="16" r="14" fill="#FFFFFF" fill-opacity="0.18" stroke="#FFFFFF" stroke-width="2"/><polygon points="18,6 10,17 16,17 14,26 22,15 16,15" fill="#FFFFFF"/></svg>`,
  boltSolid: `<svg width="22" height="22" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><polygon points="13.5,2 5,13.5 11.5,13.5 10,22 19,10.5 12.5,10.5"/></svg>`,
  explore: `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></svg>`,
  rankings: `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8 21h8M12 17v4"/><path d="M7 4h10v6a5 5 0 0 1-10 0V4z"/><path d="M7 6H4v2a3 3 0 0 0 3 3M17 6h3v2a3 3 0 0 1-3 3"/></svg>`,
  profile: `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="8" r="4"/><path d="M5 20a7 7 0 0 1 14 0"/></svg>`,
  back: `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 18l-6-6 6-6"/></svg>`,
  check: `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 13l4 4L19 7"/></svg>`,
  cross: `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M18 6L6 18M6 6l12 12"/></svg>`,
  copy: `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>`,
  search: `<svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3"/></svg>`,
  soundOn: `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M15.5 8.5a5 5 0 0 1 0 7"/><path d="M19 5a9 9 0 0 1 0 14"/></svg>`,
  soundOff: `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><line x1="23" y1="9" x2="17" y2="15"/><line x1="17" y1="9" x2="23" y2="15"/></svg>`,
};

export function topicIcon(topicId) {
  return TOPIC_SVGS[topicId] || UI_SVGS.explore;
}

export function topicTileColor(topicId, fallback) {
  return TOPIC_COLOR_MAP[topicId] || fallback || "#2596BE";
}

export function avatarIcon(avatarId) {
  return AVATAR_SVGS[avatarId] || AVATAR_SVGS.compass;
}

export function uiIcon(name) {
  return UI_SVGS[name] || "";
}

export function renderAvatarBadge(avatarId, size = "md") {
  return `<span class="avatar-badge avatar-badge--${size}">${avatarIcon(avatarId)}</span>`;
}
