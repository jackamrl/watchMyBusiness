import React, { useEffect, useState } from 'react';

interface WatchyEyeLogoProps {
  size?: 'sm' | 'md' | 'lg';
  showText?: boolean;
  /** Fond violet sombre : le texte passe en blanc. */
  surSombre?: boolean;
  className?: string;
}

const TAILLES = {
  sm: { cadre: 'size-8', oeil: 'size-5', texte: 'text-base' },
  md: { cadre: 'size-9', oeil: 'size-6', texte: 'text-lg' },
  lg: { cadre: 'size-12', oeil: 'size-8', texte: 'text-2xl' },
};

export const WatchyEyeLogo: React.FC<WatchyEyeLogoProps> = ({
  size = 'md',
  showText = true,
  surSombre = false,
  className = '',
}) => {
  const [cligne, setCligne] = useState(false);
  const taille = TAILLES[size];

  useEffect(() => {
    let fin: number | undefined;
    const id = window.setInterval(() => {
      setCligne(true);
      fin = window.setTimeout(() => setCligne(false), 180);
    }, 4500);
    return () => {
      window.clearInterval(id);
      window.clearTimeout(fin);
    };
  }, []);

  return (
    <div className={`flex items-center gap-2.5 select-none ${className}`}>
      <div
        className={`${taille.cadre} shrink-0 rounded-xl flex items-center justify-center ${
          surSombre ? 'bg-white text-marque-800' : 'bg-marque-800 text-white'
        }`}
      >
        <svg
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
          className={`${taille.oeil} transition-transform duration-150 ${cligne ? 'scale-y-[0.1]' : ''}`}
        >
          <path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7-10-7-10-7Z" />
          <circle cx="12" cy="12" r="3" fill="currentColor" />
        </svg>
      </div>

      {showText && (
        <span className={`font-titre font-bold ${taille.texte} ${surSombre ? 'text-white' : 'text-slate-900 dark:text-white'}`}>
          WatchMyBusiness
        </span>
      )}
    </div>
  );
};
