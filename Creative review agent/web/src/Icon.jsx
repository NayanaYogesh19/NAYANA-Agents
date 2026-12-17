import React from "react";

const PATHS = {
  plus: "M12 5v14M5 12h14",
  history: "M4 12a8 8 0 108-8 8 8 0 00-6 3M6 3v4h4M12 8v4l3 2",
  upload: "M12 16V4m0 0l-5 5m5-5l5 5M4 16v3a1 1 0 001 1h14a1 1 0 001-1v-3",
  clip: "M20 11.5l-8 8a5 5 0 01-7-7l8.5-8.500a3.300 3.300 0 014.700 4.700L9.700 17.200a1.700 1.700 0 01-2.400-2.400L15 7",
  send: "M4 12l16-8-6 16-3-6-7-2z",
  menu: "M4 6h16M4 12h16M4 18h16",
  close: "M6 6l12 12M18 6L6 18",
  sun: "M12 8a4 4 0 100 8 4 4 0 000-8zM12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.500 1.500m11 11L19 19M19 5l-1.500 1.500m-11 11L5 19",
  moon: "M20 14.500A8 8 0 019.500 4a8 8 0 1010.500 10.500z",
  brand: "M4 5h16v14H4zM4 10h16M9 10v9",
  external: "M14 4h6v6m0-6l-9 9M19 14v5a1 1 0 01-1 1H5a1 1 0 01-1-1V6a1 1 0 011-1h5",
  search: "M11 4a7 7 0 100 14 7 7 0 000-14zM20 20l-4-4",
  edit: "M4 20h4L19 9a2.800 2.800 0 00-4-4L4 16v4zM13.500 6.500l4 4",
  trash: "M4 7h16M10 11v6M14 11v6M5 7l1 12a1 1 0 001 1h10a1 1 0 001-1l1-12M9 7V4h6v3",
  check: "M5 12.500l4.500 4.500L19 7.500",
};

export default function Icon({ name, size = 18 }) {
  return (
    <svg className="icon" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={PATHS[name]} />
    </svg>
  );
}
