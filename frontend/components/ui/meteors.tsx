import type { CSSProperties } from "react";

// Adapted from Aceternity UI Meteors. Fixed offsets preserve server/client parity.
export function Meteors({number = 5}:{number?:number}) {
  return <div className="meteor-layer" aria-hidden="true">
    {Array.from({length:number},(_,index)=><span key={index} className="meteor" style={{
      "--meteor-offset": `${12 + (index * 31) % 73}%`,
      "--meteor-delay": `${3 + index * 11}s`,
      "--meteor-length": `${56 + index * 7}px`,
      "--meteor-period": `${number * 11}s`
    } as CSSProperties}/>)}
  </div>;
}
