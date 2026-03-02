'use client';

import { useEffect, useRef } from 'react';
import * as d3 from 'd3';
import type { ClusterData } from '@/lib/types';

interface Props {
  clusterData: ClusterData[];
  paperTitle: string;
  clusterTopics: Record<string, string>;
  assignedCluster: number;
  wordclouds: Record<string, string>;
  onWordcloudClick?: (clusterId: string, base64: string) => void;
}

interface GraphNode extends d3.SimulationNodeDatum {
  id: string;
  type: 'paper' | 'cluster';
  label: string;
  topicName?: string;
  size: number;
  similarity: number;
  papersCount?: number;
  isAssigned: boolean;
  clusterId?: number;
}

interface GraphLink extends d3.SimulationLinkDatum<GraphNode> {
  weight: number;
  strokeWidth: number;
  isMostSimilar: boolean;
}

export default function NetworkGraph({
  clusterData,
  paperTitle,
  clusterTopics,
  assignedCluster,
  wordclouds,
  onWordcloudClick,
}: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const svgRef = useRef<SVGSVGElement>(null);

  useEffect(() => {
    if (!svgRef.current || !containerRef.current || clusterData.length === 0) return;

    const width = containerRef.current.clientWidth || 800;
    const height = 500;

    // --- Build nodes ---
    const nodes: GraphNode[] = [];

    // Center node = the analyzed paper
    nodes.push({
      id: 'paper',
      type: 'paper',
      label: 'Your Paper',
      topicName: paperTitle,
      size: 22,
      similarity: 1,
      isAssigned: false,
    });

    // Similarity range for scaling
    const similarities = clusterData.map((c) => c.similarity);
    const maxSim = Math.max(...similarities);
    const minSim = Math.min(...similarities);
    const simRange = maxSim - minSim || 1;

    clusterData.forEach((cluster) => {
      const topicName =
        clusterTopics[String(cluster.cluster_id)] || cluster.topic_name || `Cluster ${cluster.cluster_id}`;
      nodes.push({
        id: `cluster_${cluster.cluster_id}`,
        type: 'cluster',
        label: `Cluster ${cluster.cluster_id}`,
        topicName,
        size: Math.max(10, Math.min(28, cluster.size * 2)),
        similarity: cluster.similarity,
        papersCount: cluster.size,
        isAssigned: cluster.is_assigned,
        clusterId: cluster.cluster_id,
      });
    });

    // --- Build links ---
    const links: GraphLink[] = clusterData.map((cluster) => {
      const normalised = (cluster.similarity - minSim) / simRange;
      const strokeWidth = 2 + normalised * 10; // 2-12
      return {
        source: 'paper',
        target: `cluster_${cluster.cluster_id}`,
        weight: cluster.similarity,
        strokeWidth,
        isMostSimilar: cluster.similarity === maxSim,
      };
    });

    // --- D3 render ---
    const svg = d3.select(svgRef.current);
    svg.selectAll('*').remove();
    svg.attr('viewBox', `0 0 ${width} ${height}`);

    const g = svg.append('g');

    // Zoom & pan
    svg.call(
      d3.zoom<SVGSVGElement, unknown>()
        .scaleExtent([0.3, 3])
        .on('zoom', (e) => g.attr('transform', e.transform)),
    );

    // Tooltip
    const tooltipId = `graph-tooltip-${Date.now()}`;
    d3.select(`#${tooltipId}`).remove();
    const tooltip = d3
      .select('body')
      .append('div')
      .attr('id', tooltipId)
      .style('position', 'absolute')
      .style('padding', '8px 12px')
      .style('background', 'rgba(30,41,59,.95)')
      .style('border', '1px solid #475569')
      .style('border-radius', '8px')
      .style('color', '#e2e8f0')
      .style('font-size', '12px')
      .style('line-height', '1.5')
      .style('pointer-events', 'none')
      .style('opacity', 0)
      .style('z-index', '200');

    // Simulation
    const simulation = d3
      .forceSimulation<GraphNode>(nodes)
      .force(
        'link',
        d3
          .forceLink<GraphNode, GraphLink>(links)
          .id((d) => d.id)
          .distance(130),
      )
      .force('charge', d3.forceManyBody().strength(-350))
      .force('center', d3.forceCenter(width / 2, height / 2))
      .force('collision', d3.forceCollide<GraphNode>().radius((d) => d.size + 8));

    // Links
    const link = g
      .append('g')
      .selectAll('line')
      .data(links)
      .join('line')
      .attr('stroke', (d) => (d.isMostSimilar ? '#6366f1' : '#64748b'))
      .attr('stroke-opacity', (d) => (d.isMostSimilar ? 0.9 : 0.6))
      .attr('stroke-width', (d) => d.strokeWidth);

    // Link similarity labels
    const linkLabels = g
      .append('g')
      .selectAll('text')
      .data(links)
      .join('text')
      .text((d) => `${(d.weight * 100).toFixed(0)}%`)
      .attr('font-size', '10px')
      .attr('font-weight', '600')
      .attr('fill', '#475569')
      .attr('text-anchor', 'middle')
      .style('pointer-events', 'none');

    // Nodes
    const node = g
      .append('g')
      .selectAll<SVGCircleElement, GraphNode>('circle')
      .data(nodes)
      .join('circle')
      .attr('r', (d) => d.size)
      .attr('fill', (d) => {
        if (d.type === 'paper') return '#ef4444';
        if (d.isAssigned) return '#6366f1';
        return '#64748b';
      })
      .attr('stroke', (d) => {
        if (d.type === 'paper') return '#fca5a5';
        if (d.isAssigned) return '#818cf8';
        return '#94a3b8';
      })
      .attr('stroke-width', (d) => (d.type === 'paper' || d.isAssigned ? 3 : 2))
      .style('cursor', (d) => (d.type === 'cluster' ? 'pointer' : 'default'))
      .on('mouseover', function (event, d) {
        d3.select(this).transition().duration(150).attr('r', d.size + 4);

        let html: string;
        if (d.type === 'paper') {
          const short = paperTitle.length > 60 ? paperTitle.slice(0, 60) + '...' : paperTitle;
          html = `<strong>Your Paper</strong><br/>${short}`;
        } else {
          html =
            `<strong>${d.topicName}</strong><br/>` +
            `Papers: ${d.papersCount}<br/>` +
            `Similarity: ${(d.similarity * 100).toFixed(1)}%` +
            (d.isAssigned ? '<br/><span style="color:#818cf8">\u2605 Assigned cluster</span>' : '') +
            (wordclouds[String(d.clusterId)] ? '<br/><em style="color:#94a3b8">Click to view wordcloud</em>' : '');
        }

        tooltip
          .html(html)
          .style('left', event.pageX + 14 + 'px')
          .style('top', event.pageY - 10 + 'px')
          .transition()
          .duration(150)
          .style('opacity', 1);
      })
      .on('mousemove', function (event) {
        tooltip.style('left', event.pageX + 14 + 'px').style('top', event.pageY - 10 + 'px');
      })
      .on('mouseout', function (_, d) {
        d3.select(this).transition().duration(150).attr('r', d.size);
        tooltip.transition().duration(200).style('opacity', 0);
      })
      .on('click', function (_, d) {
        if (d.type === 'cluster' && d.clusterId !== undefined) {
          const cid = String(d.clusterId);
          const b64 = wordclouds[cid];
          if (b64 && onWordcloudClick) {
            onWordcloudClick(cid, b64);
          }
        }
      })
      .call(
        d3
          .drag<SVGCircleElement, GraphNode>()
          .on('start', (event, d) => {
            if (!event.active) simulation.alphaTarget(0.3).restart();
            d.fx = d.x;
            d.fy = d.y;
          })
          .on('drag', (event, d) => {
            d.fx = event.x;
            d.fy = event.y;
          })
          .on('end', (event, d) => {
            if (!event.active) simulation.alphaTarget(0);
            d.fx = null;
            d.fy = null;
          }),
      );

    // Node labels (topic names)
    const labels = g
      .append('g')
      .selectAll('text')
      .data(nodes)
      .join('text')
      .text((d) => {
        if (d.type === 'paper') return 'Your Paper';
        const name = d.topicName || '';
        return name.length > 22 ? name.slice(0, 22) + '...' : name;
      })
      .attr('font-size', (d) => (d.type === 'paper' ? '12px' : '10px'))
      .attr('font-weight', (d) => (d.type === 'paper' || d.isAssigned ? '600' : '500'))
      .attr('fill', '#334155')
      .attr('text-anchor', 'middle')
      .style('pointer-events', 'none');

    // Tick
    simulation.on('tick', () => {
      link
        .attr('x1', (d) => (d.source as GraphNode).x!)
        .attr('y1', (d) => (d.source as GraphNode).y!)
        .attr('x2', (d) => (d.target as GraphNode).x!)
        .attr('y2', (d) => (d.target as GraphNode).y!);

      linkLabels
        .attr('x', (d) => ((d.source as GraphNode).x! + (d.target as GraphNode).x!) / 2)
        .attr('y', (d) => ((d.source as GraphNode).y! + (d.target as GraphNode).y!) / 2 - 5);

      node
        .attr('cx', (d) => Math.max(d.size, Math.min(width - d.size, d.x!)))
        .attr('cy', (d) => Math.max(d.size, Math.min(height - d.size, d.y!)));

      labels
        .attr('x', (d) => Math.max(d.size, Math.min(width - d.size, d.x!)))
        .attr('y', (d) => Math.max(d.size, Math.min(height - d.size, d.y!)) + d.size + 14);
    });

    return () => {
      simulation.stop();
      tooltip.remove();
    };
  }, [clusterData, paperTitle, clusterTopics, assignedCluster, wordclouds, onWordcloudClick]);

  return (
    <div className="card">
      <h3 className="card-title">🕸️ Cluster Network</h3>

      {/* Legend */}
      <div style={{ display: 'flex', gap: '1.25rem', marginBottom: '1rem', flexWrap: 'wrap', fontSize: '.8rem' }}>
        <span style={{ display: 'flex', alignItems: 'center', gap: '.35rem' }}>
          <span style={{ width: 12, height: 12, borderRadius: '50%', background: '#ef4444', display: 'inline-block' }} />
          Your Paper
        </span>
        <span style={{ display: 'flex', alignItems: 'center', gap: '.35rem' }}>
          <span style={{ width: 12, height: 12, borderRadius: '50%', background: '#6366f1', display: 'inline-block' }} />
          Assigned Cluster
        </span>
        <span style={{ display: 'flex', alignItems: 'center', gap: '.35rem' }}>
          <span style={{ width: 12, height: 12, borderRadius: '50%', background: '#64748b', display: 'inline-block' }} />
          Other Clusters
        </span>
        <span style={{ color: 'var(--text-muted)' }}>
          Line thickness = similarity · Click cluster to view wordcloud
        </span>
      </div>

      <div className="network-container" ref={containerRef}>
        <svg ref={svgRef} style={{ width: '100%', height: '500px' }} />
      </div>
    </div>
  );
}
