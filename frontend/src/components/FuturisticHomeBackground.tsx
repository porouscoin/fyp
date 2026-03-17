'use client';

export default function FuturisticHomeBackground() {
	return (
		<div className="futuristic-home-bg" aria-hidden="true">
			<div className="futuristic-home-glow futuristic-home-glow-1" />
			<div className="futuristic-home-glow futuristic-home-glow-2" />
			<div className="futuristic-home-glow futuristic-home-glow-3" />

			<div className="futuristic-home-grid" />

			<div className="futuristic-home-particles">
				{Array.from({ length: 14 }).map((_, index) => (
					<span key={index} className={`futuristic-particle p-${index + 1}`} />
				))}
			</div>
		</div>
	);
}
