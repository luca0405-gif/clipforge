import { useMemo } from "react";

/**
 * SVG-Filter für Apple-artige Linsenrefraktion am Rand von Glasflächen.
 * Technik nach VII-Cae/hyalite--liquid-glass und nikdelvin/liquid-glass (MIT): eine Verschiebungskarte,
 * deren Rot/Grün-Kanäle die x/y-Versatzrichtung zum Rand hin kodieren, wird per feDisplacementMap auf den
 * Hintergrund angewendet. Nur Chromium unterstützt url()-Filter in backdrop-filter; sonst greift Blur allein.
 */
function makeMap(size = 256, edge = 0.18): string {
  const c = document.createElement("canvas");
  c.width = c.height = size;
  const ctx = c.getContext("2d");
  if (!ctx) return "";
  const img = ctx.createImageData(size, size);
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const nx = (x / (size - 1)) * 2 - 1;
      const ny = (y / (size - 1)) * 2 - 1;
      // Abstand zum Rand (abgerundetes Rechteck, Superellipse-Näherung)
      const d = 1 - Math.pow(Math.pow(Math.abs(nx), 4) + Math.pow(Math.abs(ny), 4), 0.25);
      const k = d < edge ? Math.pow(1 - d / edge, 2) : 0;
      const i = (y * size + x) * 4;
      img.data[i] = 128 - nx * k * 127;
      img.data[i + 1] = 128 - ny * k * 127;
      img.data[i + 2] = 128;
      img.data[i + 3] = 255;
    }
  }
  ctx.putImageData(img, 0, 0);
  return c.toDataURL();
}

export function RefractionFilter() {
  const href = useMemo(() => (typeof document !== "undefined" ? makeMap() : ""), []);
  return (
    <svg width="0" height="0" style={{ position: "absolute" }} aria-hidden>
      <filter id="cf-refract" x="0" y="0" width="100%" height="100%" colorInterpolationFilters="sRGB">
        <feImage href={href} x="0" y="0" width="100%" height="100%" preserveAspectRatio="none" result="map" />
        <feDisplacementMap in="SourceGraphic" in2="map" scale="38" xChannelSelector="R" yChannelSelector="G" result="refracted" />
        <feColorMatrix in="refracted" type="saturate" values="1.15" />
      </filter>
    </svg>
  );
}
