const base = {
  width: 18, height: 18, viewBox: '0 0 24 24', fill: 'none',
  stroke: 'currentColor', strokeWidth: 2, strokeLinecap: 'round',
  strokeLinejoin: 'round', 'aria-hidden': true, focusable: false,
};

export function TruckIcon(props) {
  return (
    <svg {...base} {...props}>
      <path d="M1 8h13v8H1z" /><path d="M14 11h4l3 3v2h-7z" />
      <circle cx="6" cy="18" r="2" /><circle cx="17" cy="18" r="2" />
    </svg>
  );
}
export function RouteIcon(props) {
  return (
    <svg {...base} {...props}>
      <circle cx="6" cy="19" r="3" /><circle cx="18" cy="5" r="3" />
      <path d="M6 16V8a3 3 0 0 1 3-3h3" /><path d="M18 8v8a3 3 0 0 1-3 3h-3" />
    </svg>
  );
}
export function PinIcon(props) {
  return (
    <svg {...base} {...props}>
      <path d="M12 21s-7-5.5-7-11a7 7 0 1 1 14 0c0 5.5-7 11-7 11z" />
      <circle cx="12" cy="10" r="2.6" />
    </svg>
  );
}
export function ClockIcon(props) {
  return (
    <svg {...base} {...props}>
      <circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" />
    </svg>
  );
}
export function ScaleIcon(props) {
  return (
    <svg {...base} {...props}>
      <path d="M6 7h12l1 13H5z" /><path d="M9 7a3 3 0 0 1 6 0" />
    </svg>
  );
}
export function SunIcon(props) {
  return (
    <svg {...base} {...props}>
      <circle cx="12" cy="12" r="4" />
      <path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
    </svg>
  );
}
export function MoonIcon(props) {
  return (
    <svg {...base} {...props}><path d="M21 12.8A9 9 0 1 1 11.2 3 7 7 0 0 0 21 12.8z" /></svg>
  );
}
export function LayersIcon(props) {
  return (
    <svg {...base} {...props}>
      <path d="m12 3 9 5-9 5-9-5z" /><path d="m3 13 9 5 9-5" />
    </svg>
  );
}
export function AlertIcon(props) {
  return (
    <svg {...base} {...props}>
      <path d="M12 3 2 20h20z" /><path d="M12 10v4M12 17.5v.5" />
    </svg>
  );
}
export function CheckIcon(props) {
  return (
    <svg {...base} {...props}><path d="m4 12.5 5 5L20 6.5" /></svg>
  );
}
export function WindIcon(props) {
  return (
    <svg {...base} {...props}>
      <path d="M3 8h9a3 3 0 1 0-3-3" /><path d="M2 12h14a3 3 0 1 1-3 3" /><path d="M3 16h6" />
    </svg>
  );
}
