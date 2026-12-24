const paths = {
  add: "M12 5v14M5 12h14",
  close: "m6 6 12 12M6 18 18 6",
  search: "M18 10.7a7.3 7.3 0 1 1-14.6 0 7.3 7.3 0 1 1 14.6 0Zm-2.2 5.2 5.1 5.1",
  history: "M3 11a9 9 0 1 1 2 6.6M3 5v6h6m3-4v5l3 2",
  trash: "M3 6h18m-12 0V3h6v3M6 6l1 14q0 1 1 1h8q1 0 1-1l1-14m-8 4v7m4-7v7",
  back: "M20 12H4m7-7-7 7 7 7",
  sidebar: "M5 4h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V6q0-2 2-2ZM9 4v16",
  dock: "M5 4h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V6q0-2 2-2Zm10 0v16",
  expand: "M4 10V4h6m4 0h6v6m0 4v6h-6m-4 0H4v-6",
  send: "M12 20V4m-7 7 7-7 7 7",
  stop: "M6 6h12v12H6z",
  arrow: "M6 18 18 6M7 6h11v11",
  down: "m6 9 6 6 6-6",
  chip: "M6 5h12q1 0 1 1v12q0 1-1 1H6q-1 0-1-1V6q0-1 1-1ZM9 9h6v6H9zM9 2v3m6-3v3m0 14v3m-6-3v3M2 9h3m-3 6h3m14 0h3m-3-6h3",
  compare: "m2 12 4-8 4 8a5.2 5.2 0 0 1-8 0Zm12 0 4-8 4 8a5.2 5.2 0 0 1-8 0ZM4 4h16m-8-2v18m-5 0h10",
  shield: "M4 5q5-.5 8-3 3 2.5 8 3v6q0 6-8 11-8-5-8-11V5ZM8.5 11.5l2.5 2.5 4.5-5",
  book: "M12 6q-5-3-10-1v14q5-2 10 1 5-3 10-1V5q-5-2-10 1Zm0 0v14",
  source: "M5 3h10l4 4v14H5zM9 11h6m-6 5h4",
  edit: "m4 16 12-12a2.8 2.8 0 0 1 4 4L8 20l-5 1Zm10-10 4 4",
  copy: "M10 8h9a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-9a2 2 0 0 1-2-2v-9a2 2 0 0 1 2-2ZM4 15a2 2 0 0 1-1-2V5q0-2 2-2h8a2 2 0 0 1 2 1",
  quote: "M4 5h6v7l-4 6H4l3-7H4ZM14 5h6v7l-4 6h-2l3-7h-3Z",
  at: "M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0Zm0-4v6c0 5 6 3 6-2a10 10 0 1 0-5 8.66",
  research: "M3 19h18M5 16l4-5 4 2 6-8m-5 0h5v5",
  chat: "M21 12a9 9 0 0 1-13 8l-5 1 1-5a9 9 0 1 1 17-4ZM8 10h8m-8 4h5",
};

export function Glyph({ name, size = 18 }: { name: keyof typeof paths; size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill={name === "stop" ? "currentColor" : "none"}
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
    >
      <path d={paths[name]} />
    </svg>
  );
}

export function Star({ size = 24 }: { size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 48 48"
      fill="none"
      stroke="currentColor"
      strokeLinejoin="round"
      strokeWidth={size < 30 ? 2.8 : 1.9}
      aria-hidden
    >
      {[0, 45, 90, 135, 180, 225, 270, 315].map((deg) => (
        <path key={deg} transform={"rotate(" + deg + " 24 24)"} d="M24 2 28.4 13.4 24 24 19.6 13.4Z" />
      ))}
    </svg>
  );
}
