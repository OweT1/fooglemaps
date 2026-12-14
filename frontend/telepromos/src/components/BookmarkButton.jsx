import { useBookmarks } from "../context/BookmarksContext";

export default function BookmarkButton({
  deal,
  size = 18,
  className = "",
  stopPropagation = false,
}) {
  const { isBookmarked, toggleBookmark } = useBookmarks();
  const active = isBookmarked(deal.id);

  function onClick(event) {
    if (stopPropagation) {
      event.preventDefault();
      event.stopPropagation();
    }
    toggleBookmark(deal);
  }

  return (
    <button
      type="button"
      className={`bookmark-btn ${active ? "is-active" : ""} ${className}`}
      aria-label={active ? "Remove bookmark" : "Save deal"}
      aria-pressed={active}
      onClick={onClick}
    >
      <svg
        width={size}
        height={size}
        viewBox="0 0 24 24"
        fill={active ? "currentColor" : "none"}
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <path d="M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z" />
      </svg>
    </button>
  );
}
