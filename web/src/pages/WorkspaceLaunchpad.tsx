import type { ProjectCard } from "../api/types";
import { Icon, formatNumber, plural } from "../components/ui";
import { taskLabel } from "../importing/tasks";
import { routeHref } from "../router";
import { projectTone, useRecentProjects } from "../shell/preferences";

/** Suggestions come from recorded workspace state, never a claimed quality score. */
export function WorkspaceLaunchpad({ cards }: { cards: ProjectCard[] }) {
  const recent = useRecentProjects();
  const selected = recent.map((name) => cards.find((card) => card.name === name)).find(Boolean)
    ?? [...cards].sort((a, b) => (b.updated ?? "").localeCompare(a.updated ?? "") || a.name.localeCompare(b.name))[0];
  if (!selected) return null;
  const project = selected.name;
  const remaining = Math.max(0, selected.images - selected.verified);
  const next = selected.images === 0 ? {
    icon: "import", title: "Bring in your first dataset", label: "Import data",
    description: "Check your images and annotations before adding them to this project.",
    href: routeHref({ name: "import", project }),
  } : remaining > 0 ? {
    icon: "review", title: "Keep your review moving", label: "Continue review",
    description: `${plural(remaining, "image")} still unverified in this project. Open the review queue to inspect them.`,
    href: routeHref({ name: "images", project, review: true }),
  } : selected.runs === 0 ? {
    icon: "runs", title: "Measure your first baseline", label: "Explore training",
    description: "Your images are verified. Check dataset approval and evaluation splits before training.",
    href: routeHref({ name: "runs", project }),
  } : {
    icon: "findings", title: "Look closer at model errors", label: "Explore findings",
    description: "Use recorded predictions to inspect difficult samples and decide what to review next.",
    href: routeHref({ name: "findings", project }),
  };
  return <section className="workspace-launchpad" aria-label="Continue working">
    <div className="resume-project">
      <div className="resume-project-heading"><span className="dashboard-eyebrow">CONTINUE WORKING</span><span className="resume-project-caption">{recent.includes(project) ? "Recently opened" : "Latest project"}</span></div>
      <div className="resume-project-identity"><span className={`project-monogram tone-${projectTone(project)}`}><Icon name="folder" size={24} /></span><div><h2 title={project}>{project}</h2><p>{selected.tasks.map(taskLabel).join(" · ") || "Your next dataset starts here"}</p></div></div>
      <div className="resume-project-foot"><span>{formatNumber(selected.images)} images<span aria-hidden="true"> · </span>{plural(selected.runs, "run")}</span><a className="button" href={routeHref({ name: "overview", project })}>Open project<Icon name="chevron" size={15} /></a></div>
    </div>
    <div className="next-step"><span className="next-step-symbol"><Icon name={next.icon} size={23} /></span><div><span className="dashboard-eyebrow">SUGGESTED NEXT STEP</span><h3>{next.title}</h3><p>{next.description}</p><a className="section-link" href={next.href}>{next.label}<Icon name="chevron" size={14} /></a></div></div>
  </section>;
}
