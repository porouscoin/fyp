'use client';

import { useRef, useEffect, useState, useMemo } from 'react';
import Link from 'next/link';
import Image from 'next/image';
import { motion, useInView, useScroll, useTransform, AnimatePresence } from 'framer-motion';

/* ═══════════════════════════════════════════════════════
   Feature data
═══════════════════════════════════════════════════════ */
const features = [
  {
    icon: '🔍',
    title: 'Find Similar Papers',
    description:
      'Search by keywords, upload PDFs, or paste ArXiv IDs to discover semantically related research using AI-powered embeddings.',
    link: '/search',
    color: '#0891b2',
    gradient: 'linear-gradient(135deg, #0891b2, #06b6d4)',
  },
  {
    icon: '📝',
    title: 'AI Paper Summaries',
    description:
      'Generate comprehensive section-by-section summaries of any research paper, streamed in real-time.',
    link: '/library',
    color: '#0d9488',
    gradient: 'linear-gradient(135deg, #0d9488, #10b981)',
  },
  {
    icon: '💬',
    title: 'Smart Paper Q&A',
    description:
      'Ask questions about any paper and get answers with source citations and inline PDF highlighting.',
    link: '/library',
    color: '#6366f1',
    gradient: 'linear-gradient(135deg, #6366f1, #8b5cf6)',
  },
  {
    icon: '📈',
    title: 'Research Trends',
    description:
      'Visualize publication trends, track topic momentum, and forecast future research directions.',
    link: '/trends',
    color: '#f59e0b',
    gradient: 'linear-gradient(135deg, #f59e0b, #f97316)',
  },
  {
    icon: '🕸️',
    title: 'Network Visualization',
    description:
      'Explore interactive force-directed graphs revealing how papers cluster by topic and similarity.',
    link: '/search',
    color: '#ec4899',
    gradient: 'linear-gradient(135deg, #ec4899, #f43f5e)',
  },
  {
    icon: '🏛️',
    title: 'Venue Analysis',
    description:
      'Discover top venues, topic specialization heatmaps, and detailed venue-level research patterns.',
    link: '/trends',
    color: '#8b5cf6',
    gradient: 'linear-gradient(135deg, #8b5cf6, #a855f7)',
  },
];

/* ═══════════════════════════════════════════════════════
   Animation variants
═══════════════════════════════════════════════════════ */
const fadeInUp = {
  hidden: { opacity: 0, y: 50 },
  visible: { opacity: 1, y: 0 },
};

const scaleIn = {
  hidden: { opacity: 0, scale: 0.8, y: 30 },
  visible: { opacity: 1, scale: 1, y: 0 },
};

/* ═══════════════════════════════════════════════════════
   Orbiting constellation hero animation
═══════════════════════════════════════════════════════ */

// Generate orbit points
function orbitPoints(cx: number, cy: number, rx: number, ry: number, count: number, offset = 0) {
  return Array.from({ length: count }, (_, i) => {
    const angle = (2 * Math.PI * i) / count + offset;
    return { x: cx + rx * Math.cos(angle), y: cy + ry * Math.sin(angle) };
  });
}

function HeroConstellation() {
  const center = { x: 240, y: 240 };
  const ring1 = orbitPoints(center.x, center.y, 90, 65, 6, 0);
  const ring2 = orbitPoints(center.x, center.y, 160, 120, 8, Math.PI / 8);
  const ring3 = orbitPoints(center.x, center.y, 210, 160, 10, Math.PI / 5);

  const nodeColors = ['#0891b2', '#06b6d4', '#0d9488', '#10b981', '#6366f1', '#8b5cf6', '#f59e0b', '#ec4899', '#f97316', '#a855f7'];

  return (
    <motion.svg
      viewBox="0 0 480 480"
      className="hero-constellation-svg"
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      transition={{ duration: 1 }}
    >
      <defs>
        <filter id="heroGlow">
          <feGaussianBlur stdDeviation="6" result="coloredBlur" />
          <feMerge>
            <feMergeNode in="coloredBlur" />
            <feMergeNode in="SourceGraphic" />
          </feMerge>
        </filter>
        <filter id="softGlow">
          <feGaussianBlur stdDeviation="3" result="coloredBlur" />
          <feMerge>
            <feMergeNode in="coloredBlur" />
            <feMergeNode in="SourceGraphic" />
          </feMerge>
        </filter>
        <radialGradient id="centerGrad" cx="50%" cy="50%" r="50%">
          <stop offset="0%" stopColor="#0891b2" stopOpacity="0.9" />
          <stop offset="100%" stopColor="#0d9488" stopOpacity="0.6" />
        </radialGradient>
        <linearGradient id="ring1Grad" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="#0891b2" stopOpacity="0.15" />
          <stop offset="50%" stopColor="#06b6d4" stopOpacity="0.08" />
          <stop offset="100%" stopColor="#0891b2" stopOpacity="0.15" />
        </linearGradient>
        <linearGradient id="ring2Grad" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="#6366f1" stopOpacity="0.12" />
          <stop offset="50%" stopColor="#8b5cf6" stopOpacity="0.06" />
          <stop offset="100%" stopColor="#6366f1" stopOpacity="0.12" />
        </linearGradient>
        <linearGradient id="ring3Grad" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="#f59e0b" stopOpacity="0.10" />
          <stop offset="50%" stopColor="#ec4899" stopOpacity="0.05" />
          <stop offset="100%" stopColor="#f59e0b" stopOpacity="0.10" />
        </linearGradient>
      </defs>

      {/* Orbit rings */}
      <motion.ellipse
        cx={center.x} cy={center.y} rx={90} ry={65}
        fill="none" stroke="url(#ring1Grad)" strokeWidth={1.5}
        strokeDasharray="6 4"
        initial={{ opacity: 0, scale: 0.3 }}
        animate={{ opacity: 1, scale: 1, rotate: 360 }}
        transition={{ opacity: { duration: 0.8, delay: 0.3 }, scale: { duration: 0.8, delay: 0.3 }, rotate: { duration: 50, repeat: Infinity, ease: 'linear' } }}
        style={{ transformOrigin: `${center.x}px ${center.y}px` }}
      />
      <motion.ellipse
        cx={center.x} cy={center.y} rx={160} ry={120}
        fill="none" stroke="url(#ring2Grad)" strokeWidth={1}
        strokeDasharray="8 6"
        initial={{ opacity: 0, scale: 0.3 }}
        animate={{ opacity: 1, scale: 1, rotate: -360 }}
        transition={{ opacity: { duration: 0.8, delay: 0.5 }, scale: { duration: 0.8, delay: 0.5 }, rotate: { duration: 80, repeat: Infinity, ease: 'linear' } }}
        style={{ transformOrigin: `${center.x}px ${center.y}px` }}
      />
      <motion.ellipse
        cx={center.x} cy={center.y} rx={210} ry={160}
        fill="none" stroke="url(#ring3Grad)" strokeWidth={0.8}
        strokeDasharray="10 8"
        initial={{ opacity: 0, scale: 0.3 }}
        animate={{ opacity: 1, scale: 1, rotate: 360 }}
        transition={{ opacity: { duration: 0.8, delay: 0.7 }, scale: { duration: 0.8, delay: 0.7 }, rotate: { duration: 120, repeat: Infinity, ease: 'linear' } }}
        style={{ transformOrigin: `${center.x}px ${center.y}px` }}
      />

      {/* Connection lines from center to ring1 nodes */}
      {ring1.map((pt, i) => (
        <motion.line
          key={`l1-${i}`}
          x1={center.x} y1={center.y} x2={pt.x} y2={pt.y}
          stroke="#0891b2" strokeWidth={0.6} strokeOpacity={0.15}
          initial={{ pathLength: 0, opacity: 0 }}
          animate={{ pathLength: 1, opacity: 1 }}
          transition={{ duration: 1.5, delay: 1 + i * 0.1 }}
        />
      ))}

      {/* Cross-connections ring1 to ring2 */}
      {ring1.map((pt, i) => {
        const target = ring2[i % ring2.length];
        return (
          <motion.line
            key={`l2-${i}`}
            x1={pt.x} y1={pt.y} x2={target.x} y2={target.y}
            stroke="#6366f1" strokeWidth={0.4} strokeOpacity={0.12}
            initial={{ pathLength: 0, opacity: 0 }}
            animate={{ pathLength: 1, opacity: 1 }}
            transition={{ duration: 1.5, delay: 1.5 + i * 0.1 }}
          />
        );
      })}

      {/* Ring 3 nodes */}
      {ring3.map((pt, i) => (
        <motion.circle
          key={`r3-${i}`}
          cx={pt.x} cy={pt.y} r={3}
          fill={nodeColors[i % nodeColors.length]}
          initial={{ scale: 0, opacity: 0 }}
          animate={{ scale: [1, 1.4, 1], opacity: [0.4, 0.7, 0.4] }}
          transition={{ scale: { duration: 3 + i * 0.3, repeat: Infinity, delay: 2 + i * 0.15 }, opacity: { duration: 3 + i * 0.3, repeat: Infinity, delay: 2 + i * 0.15 } }}
          style={{ transformOrigin: `${pt.x}px ${pt.y}px` }}
        />
      ))}

      {/* Ring 2 nodes */}
      {ring2.map((pt, i) => (
        <motion.circle
          key={`r2-${i}`}
          cx={pt.x} cy={pt.y} r={5}
          fill={nodeColors[(i + 3) % nodeColors.length]}
          filter="url(#softGlow)"
          initial={{ scale: 0, opacity: 0 }}
          animate={{ scale: 1, opacity: 0.75 }}
          transition={{ type: 'spring', stiffness: 150, damping: 12, delay: 0.8 + i * 0.1 }}
          style={{ transformOrigin: `${pt.x}px ${pt.y}px` }}
        />
      ))}

      {/* Ring 1 nodes */}
      {ring1.map((pt, i) => (
        <motion.circle
          key={`r1-${i}`}
          cx={pt.x} cy={pt.y} r={7}
          fill={nodeColors[i % nodeColors.length]}
          filter="url(#softGlow)"
          initial={{ scale: 0, opacity: 0 }}
          animate={{ scale: 1, opacity: 0.85 }}
          transition={{ type: 'spring', stiffness: 180, damping: 10, delay: 0.5 + i * 0.1 }}
          style={{ transformOrigin: `${pt.x}px ${pt.y}px` }}
        />
      ))}

      {/* Center node — big glow */}
      <motion.circle
        cx={center.x} cy={center.y} r={18}
        fill="url(#centerGrad)"
        filter="url(#heroGlow)"
        initial={{ scale: 0 }}
        animate={{ scale: 1 }}
        transition={{ type: 'spring', stiffness: 120, damping: 8, delay: 0.2 }}
        style={{ transformOrigin: `${center.x}px ${center.y}px` }}
      />

      {/* Pulse rings from center */}
      {[0, 1, 2].map((i) => (
        <motion.circle
          key={`pulse-${i}`}
          cx={center.x} cy={center.y}
          fill="none" stroke="#0891b2" strokeWidth={1.5}
          initial={{ r: 18, opacity: 0 }}
          animate={{ r: [18, 55, 90], opacity: [0.4, 0.15, 0] }}
          transition={{ duration: 4, repeat: Infinity, delay: i * 1.3, ease: 'easeOut' }}
        />
      ))}

      {/* Traveling particles along orbits */}
      {[0, 1, 2].map((i) => (
        <motion.circle
          key={`travel-${i}`}
          r={2.5}
          fill="#06b6d4"
          filter="url(#softGlow)"
          initial={{ opacity: 0 }}
          animate={{
            opacity: [0, 0.9, 0.9, 0],
            cx: ring1.map((p) => p.x).concat(ring1[0].x),
            cy: ring1.map((p) => p.y).concat(ring1[0].y),
          }}
          transition={{
            duration: 8,
            repeat: Infinity,
            delay: i * 2.7,
            ease: 'linear',
          }}
        />
      ))}
    </motion.svg>
  );
}

/* ═══════════════════════════════════════════════════════
   Floating particles background — enhanced
═══════════════════════════════════════════════════════ */
function FloatingParticles() {
  const [particles, setParticles] = useState<
    { x: number; y: number; size: number; dur: number; delay: number; color: string }[]
  >([]);

  useEffect(() => {
    const colors = ['#0891b2', '#06b6d4', '#6366f1', '#8b5cf6', '#0d9488', '#ec4899'];
    setParticles(
      Array.from({ length: 40 }, () => ({
        x: Math.random() * 100,
        y: Math.random() * 100,
        size: Math.random() * 3 + 1.5,
        dur: Math.random() * 14 + 8,
        delay: Math.random() * 6,
        color: colors[Math.floor(Math.random() * colors.length)],
      }))
    );
  }, []);

  if (!particles.length) return null;

  return (
    <div className="landing-particles">
      {particles.map((p, i) => (
        <motion.div
          key={i}
          className="landing-particle"
          style={{
            left: `${p.x}%`,
            top: `${p.y}%`,
            width: p.size,
            height: p.size,
            background: p.color,
          }}
          animate={{
            y: [0, -30, 0],
            x: [0, Math.random() * 10 - 5, 0],
            opacity: [0.08, 0.35, 0.08],
          }}
          transition={{ duration: p.dur, repeat: Infinity, delay: p.delay, ease: 'easeInOut' }}
        />
      ))}
    </div>
  );
}

/* ═══════════════════════════════════════════════════════
   Animated stat counter
═══════════════════════════════════════════════════════ */
function AnimatedStat({ value, label, suffix = '' }: { value: number; label: string; suffix?: string }) {
  const ref = useRef(null);
  const inView = useInView(ref, { once: true });
  const [count, setCount] = useState(0);

  useEffect(() => {
    if (!inView) return;
    let start = 0;
    const step = Math.max(1, Math.floor(value / 40));
    const timer = setInterval(() => {
      start += step;
      if (start >= value) {
        setCount(value);
        clearInterval(timer);
      } else {
        setCount(start);
      }
    }, 30);
    return () => clearInterval(timer);
  }, [inView, value]);

  return (
    <motion.div
      ref={ref}
      className="stat-item"
      initial={{ opacity: 0, y: 20 }}
      animate={inView ? { opacity: 1, y: 0 } : {}}
      transition={{ duration: 0.5 }}
    >
      <span className="stat-value">
        {count.toLocaleString()}{suffix}
      </span>
      <span className="stat-label">{label}</span>
    </motion.div>
  );
}

/* ═══════════════════════════════════════════════════════
   Feature card — glassmorphism + glow
═══════════════════════════════════════════════════════ */
function FeatureCard({ feature, index }: { feature: (typeof features)[0]; index: number }) {
  const ref = useRef(null);
  const inView = useInView(ref, { once: true, margin: '-80px' });
  const [hovered, setHovered] = useState(false);

  return (
    <motion.div
      ref={ref}
      className="landing-feature-card"
      variants={fadeInUp}
      initial="hidden"
      animate={inView ? 'visible' : 'hidden'}
      transition={{ duration: 0.55, delay: index * 0.08, ease: [0.25, 0.46, 0.45, 0.94] }}
      whileHover={{ y: -10, transition: { duration: 0.3, ease: 'easeOut' } }}
      onHoverStart={() => setHovered(true)}
      onHoverEnd={() => setHovered(false)}
      style={{
        '--card-color': feature.color,
      } as React.CSSProperties}
    >
      {/* Top gradient line */}
      <motion.div
        className="feature-card-glow"
        style={{ background: feature.gradient }}
        animate={{ opacity: hovered ? 1 : 0 }}
        transition={{ duration: 0.3 }}
      />
      
      <div className="feature-icon-wrapper" style={{ background: feature.gradient }}>
        <span className="feature-icon">{feature.icon}</span>
      </div>
      <h3 className="feature-title">{feature.title}</h3>
      <p className="feature-description">{feature.description}</p>
      <Link href={feature.link} className="feature-cta">
        Get Started
        <motion.svg
          width="18"
          height="18"
          viewBox="0 0 18 18"
          fill="none"
          animate={{ x: hovered ? 4 : 0 }}
          transition={{ duration: 0.2 }}
        >
          <path d="M7 4l5 5-5 5" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
        </motion.svg>
      </Link>
    </motion.div>
  );
}

/* ═══════════════════════════════════════════════════════
   Step card — connected timeline
═══════════════════════════════════════════════════════ */
function StepCard({
  number,
  title,
  description,
  icon,
  index,
  isLast,
}: {
  number: number;
  title: string;
  description: string;
  icon: string;
  index: number;
  isLast: boolean;
}) {
  const ref = useRef(null);
  const inView = useInView(ref, { once: true, margin: '-60px' });

  return (
    <motion.div
      ref={ref}
      className="landing-step-card"
      variants={scaleIn}
      initial="hidden"
      animate={inView ? 'visible' : 'hidden'}
      transition={{ duration: 0.55, delay: index * 0.18, ease: [0.25, 0.46, 0.45, 0.94] }}
    >
      <div className="step-number-ring">
        <motion.div
          className="step-number"
          animate={inView ? { rotate: [0, 10, -10, 0] } : {}}
          transition={{ duration: 0.6, delay: index * 0.18 + 0.4 }}
        >
          {number}
        </motion.div>
      </div>
      {!isLast && <div className="step-connector" />}
      <div className="step-icon">{icon}</div>
      <h3 className="step-title">{title}</h3>
      <p className="step-description">{description}</p>
    </motion.div>
  );
}

/* ═══════════════════════════════════════════════════════
   Scrolling text marquee
═══════════════════════════════════════════════════════ */
function Marquee() {
  const words = ['Discover', 'Analyze', 'Summarize', 'Explore', 'Visualize', 'Research', 'Connect', 'Understand'];
  return (
    <div className="marquee-wrapper">
      <motion.div
        className="marquee-track"
        animate={{ x: ['0%', '-50%'] }}
        transition={{ duration: 25, repeat: Infinity, ease: 'linear' }}
      >
        {[...words, ...words].map((w, i) => (
          <span key={i} className="marquee-word">
            {w} <span className="marquee-dot" />
          </span>
        ))}
      </motion.div>
    </div>
  );
}

/* ═══════════════════════════════════════════════════════
   Mouse-following gradient on hero
═══════════════════════════════════════════════════════ */
function useMouseGlow(ref: React.RefObject<HTMLElement | null>) {
  const [pos, setPos] = useState({ x: 50, y: 50 });

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const handler = (e: MouseEvent) => {
      const rect = el.getBoundingClientRect();
      setPos({
        x: ((e.clientX - rect.left) / rect.width) * 100,
        y: ((e.clientY - rect.top) / rect.height) * 100,
      });
    };
    el.addEventListener('mousemove', handler);
    return () => el.removeEventListener('mousemove', handler);
  }, [ref]);

  return pos;
}

/* ═══════════════════════════════════════════════════════
   Landing Page
═══════════════════════════════════════════════════════ */
export default function LandingPage() {
  const heroRef = useRef<HTMLElement | null>(null);
  const { scrollYProgress } = useScroll({
    target: heroRef,
    offset: ['start start', 'end start'],
  });
  const heroOpacity = useTransform(scrollYProgress, [0, 1], [1, 0]);
  const heroScale = useTransform(scrollYProgress, [0, 1], [1, 0.92]);
  const heroY = useTransform(scrollYProgress, [0, 1], [0, 80]);
  const mousePos = useMouseGlow(heroRef);

  const [scrolled, setScrolled] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  useEffect(() => {
    const handler = () => setScrolled(window.scrollY > 20);
    window.addEventListener('scroll', handler, { passive: true });
    return () => window.removeEventListener('scroll', handler);
  }, []);

  return (
    <div className="landing">
      {/* ─── Navigation ─── */}
      <nav className={`landing-nav ${scrolled ? 'landing-nav-scrolled' : ''}`}>
        <div className="landing-nav-brand">
          <div className="navbar-logo">
            <Image src="/resembl.png" alt="resembl logo" width={48} height={48} className="navbar-logo-img" />
          </div>
          <span className="navbar-title">resembl</span>
        </div>
        <div className={`landing-nav-links ${mobileMenuOpen ? 'landing-nav-open' : ''}`}>
          <a href="#features" className="landing-nav-link" onClick={() => setMobileMenuOpen(false)}>Features</a>
          <a href="#how-it-works" className="landing-nav-link" onClick={() => setMobileMenuOpen(false)}>How it works</a>
          <Link href="/search?nav=open" className="btn btn-primary landing-btn-sm" onClick={() => setMobileMenuOpen(false)}>
            Get Started
          </Link>
        </div>
        <button
          className="landing-hamburger"
          onClick={() => setMobileMenuOpen(!mobileMenuOpen)}
          aria-label="Toggle menu"
        >
          <span className={`hamburger-line ${mobileMenuOpen ? 'open' : ''}`} />
          <span className={`hamburger-line ${mobileMenuOpen ? 'open' : ''}`} />
          <span className={`hamburger-line ${mobileMenuOpen ? 'open' : ''}`} />
        </button>
      </nav>

      {/* ─── Hero ─── */}
      <motion.section
        ref={heroRef}
        className="landing-hero"
        style={{ opacity: heroOpacity, scale: heroScale, y: heroY }}
      >
        {/* Mouse-following gradient */}
        <div
          className="hero-mouse-glow"
          style={{
            background: `radial-gradient(600px circle at ${mousePos.x}% ${mousePos.y}%, rgba(8,145,178,0.08), transparent 60%)`,
          }}
        />

        {/* Mesh gradient bg */}
        <div className="hero-mesh-bg" />

        {/* Background glows */}
        <motion.div
          className="hero-bg-glow hero-glow-1"
          animate={{ x: [0, 30, -20, 0], y: [0, -20, 30, 0] }}
          transition={{ duration: 18, repeat: Infinity, ease: 'easeInOut' }}
        />
        <motion.div
          className="hero-bg-glow hero-glow-2"
          animate={{ x: [0, -25, 15, 0], y: [0, 25, -15, 0] }}
          transition={{ duration: 22, repeat: Infinity, ease: 'easeInOut' }}
        />
        <motion.div
          className="hero-bg-glow hero-glow-3"
          animate={{ x: [0, 20, -30, 0], y: [0, -30, 20, 0], scale: [1, 1.2, 0.9, 1] }}
          transition={{ duration: 15, repeat: Infinity, ease: 'easeInOut' }}
        />

        <FloatingParticles />

        {/* Hero content */}
        <div className="landing-hero-content">
          <motion.h1
            className="hero-heading"
            initial={{ opacity: 0, y: 40 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.7, delay: 0.1, ease: [0.25, 0.46, 0.45, 0.94] }}
          >
            Discover, Analyze &<br />
            <span className="hero-heading-accent">Understand Research</span>
          </motion.h1>

          <motion.p
            className="hero-subheading"
            initial={{ opacity: 0, y: 30 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.7, delay: 0.25, ease: [0.25, 0.46, 0.45, 0.94] }}
          >
            Find similar papers, generate summaries, ask questions about any paper, and explore
            research trends — all in one intelligent platform.
          </motion.p>

          <motion.div
            className="hero-actions"
            initial={{ opacity: 0, y: 30 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.7, delay: 0.4, ease: [0.25, 0.46, 0.45, 0.94] }}
          >
            <Link href="/search?nav=open" className="btn-hero-primary">
              <span>Get Started</span>
              <svg width="20" height="20" viewBox="0 0 20 20" fill="none">
                <path d="M7 4l8 6-8 6" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            </Link>
            <a href="#features" className="btn-hero-secondary">
              Explore Features
            </a>
          </motion.div>

          {/* Stats strip */}
          <motion.div
            className="hero-stats"
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.6, delay: 0.6 }}
          >
            <AnimatedStat value={50000} label="Papers Indexed" suffix="+" />
            <div className="stat-divider" />
            <AnimatedStat value={200} label="Research Topics" suffix="+" />
            <div className="stat-divider" />
            <AnimatedStat value={6} label="Analysis Tools" />
          </motion.div>
        </div>

        {/* Constellation visual */}
        <motion.div
          className="landing-hero-visual"
          initial={{ opacity: 0, scale: 0.7, rotate: -5 }}
          animate={{ opacity: 1, scale: 1, rotate: 0 }}
          transition={{ duration: 1.2, delay: 0.3, ease: [0.25, 0.46, 0.45, 0.94] }}
        >
          <div className="hero-visual-container">
            <HeroConstellation />
            {/* Glass card floating over the constellation */}
            <motion.div
              className="hero-glass-card"
              animate={{ y: [0, -12, 0] }}
              transition={{ duration: 5, repeat: Infinity, ease: 'easeInOut' }}
            >
              <div className="glass-card-dot" style={{ background: '#10b981' }} />
              <span>Paper analyzed successfully</span>
            </motion.div>
            <motion.div
              className="hero-glass-card hero-glass-card-2"
              animate={{ y: [0, 10, 0] }}
              transition={{ duration: 6, repeat: Infinity, ease: 'easeInOut', delay: 1.5 }}
            >
              <div className="glass-card-dot" style={{ background: '#6366f1' }} />
              <span>12 similar papers found</span>
            </motion.div>
          </div>
        </motion.div>
      </motion.section>

      {/* ─── Marquee divider ─── */}
      <Marquee />

      {/* ─── Features ─── */}
      <section id="features" className="landing-features">
        <div className="landing-section-header">
          <motion.span
            className="section-tag"
            initial={{ opacity: 0, y: 20 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
            transition={{ duration: 0.4 }}
          >
            Features
          </motion.span>
          <motion.h2
            className="section-heading"
            initial={{ opacity: 0, y: 30 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
            transition={{ duration: 0.5, delay: 0.05 }}
          >
            Everything you need to
            <br />
            <span className="hero-heading-accent">navigate research</span>
          </motion.h2>
          <motion.p
            className="section-subheading"
            initial={{ opacity: 0, y: 20 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
            transition={{ duration: 0.5, delay: 0.1 }}
          >
            From discovery to deep understanding — powerful tools designed for researchers.
          </motion.p>
        </div>

        <div className="features-grid">
          {features.map((f, i) => (
            <FeatureCard key={f.title} feature={f} index={i} />
          ))}
        </div>
      </section>

      {/* ─── How It Works ─── */}
      <section id="how-it-works" className="landing-how-it-works">
        <div className="landing-section-header">
          <motion.span
            className="section-tag"
            initial={{ opacity: 0, y: 20 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
            transition={{ duration: 0.4 }}
          >
            How it works
          </motion.span>
          <motion.h2
            className="section-heading"
            initial={{ opacity: 0, y: 30 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
            transition={{ duration: 0.5, delay: 0.05 }}
          >
            Three steps to <span className="hero-heading-accent">insight</span>
          </motion.h2>
        </div>

        <div className="steps-grid">
          {[
            { n: 1, icon: '📄', title: 'Upload or Search', desc: 'Search by keywords, paste an ArXiv link, or drag-and-drop a PDF to begin your research journey.' },
            { n: 2, icon: '🤖', title: 'AI Analysis', desc: 'Our engine processes your paper, generates embeddings, and maps connections across the research landscape.' },
            { n: 3, icon: '🔭', title: 'Explore & Discover', desc: 'View similar papers, read AI summaries, ask questions, and visualize clusters and trends.' },
          ].map((s, i) => (
            <StepCard key={s.n} number={s.n} icon={s.icon} title={s.title} description={s.desc} index={i} isLast={i === 2} />
          ))}
        </div>
      </section>

      {/* ─── CTA ─── */}
      <section className="landing-cta">
        <motion.div
          className="cta-content"
          initial={{ opacity: 0, y: 40 }}
          whileInView={{ opacity: 1, y: 0 }}
          viewport={{ once: true }}
          transition={{ duration: 0.7 }}
        >
          <div className="cta-glow" />
          <h2 className="cta-heading">Ready to explore the research landscape?</h2>
          <p className="cta-subheading">
            Start analyzing papers, discovering connections, and gaining insights in minutes.
          </p>
          <Link href="/search?nav=open" className="btn-hero-primary">
            <span>Start Analyzing Papers</span>
            <svg width="20" height="20" viewBox="0 0 20 20" fill="none">
              <path d="M7 4l8 6-8 6" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </Link>
        </motion.div>
      </section>

      {/* ─── Footer ─── */}
      <footer className="landing-footer">
        <div className="footer-content">
          <div className="footer-brand">
            <div className="navbar-logo">
              <Image src="/resembl.png" alt="resembl logo" width={48} height={48} className="navbar-logo-img" />
            </div>
            <span className="navbar-title">resembl</span>
          </div>
          <p className="footer-copy">&copy; 2026 resembl. Research paper analysis platform.</p>
        </div>
      </footer>
    </div>
  );
}
