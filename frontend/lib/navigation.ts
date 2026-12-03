import {
  Activity,
  Box,
  CalendarDays,
  ClipboardList,
  FileSearch,
  FolderOpen,
  GitFork,
  LayoutDashboard,
  Network,
  ScanLine,
  Settings,
  Truck,
} from "lucide-react";

export const projectOverview = { href: "/", label: "Project overview", icon: LayoutDashboard };

export const sections = [
  {
    slug: "twin",
    label: "Digital twin",
    icon: Box,
    description: "Explore imported IFC geometry and inspect equipment and planned site changes.",
    empty: "The IFC import and model viewer are planned.",
  },
  {
    slug: "graph",
    label: "Dependency graph",
    icon: Network,
    description: "Trace relationships between equipment, activities and systems.",
    empty: "Graph projection and dependency discovery are planned.",
  },
  {
    slug: "findings",
    label: "Anomalies and findings",
    icon: ClipboardList,
    description: "Review modeled constraint violations and unresolved conditions.",
    empty: "Findings will appear when the constraint engines are connected.",
  },
  {
    slug: "timeline",
    label: "Construction timeline",
    icon: CalendarDays,
    description: "Inspect activities, delivery estimates and time-dependent geometry.",
    empty: "Timeline data will appear after schedule import and snapshot assembly.",
  },
  {
    slug: "procurement",
    label: "Procurement and equipment",
    icon: Truck,
    description: "Follow orders, equipment dimensions and supplier arrival estimates.",
    empty: "Procurement imports and equipment linking are planned.",
  },
  {
    slug: "observations",
    label: "Site observations",
    icon: ScanLine,
    description: "Review calibrated, object-only site captures.",
    empty: "Calibrated capture and observation review are planned.",
  },
  {
    slug: "scenarios",
    label: "Scenario simulation",
    icon: GitFork,
    description: "Compare hypothetical site and schedule changes for a selected world version.",
    empty: "Scenario evaluation and recovery planning are planned.",
  },
  {
    slug: "evidence",
    label: "Evidence explorer",
    icon: FileSearch,
    description: "Inspect the source records and computations behind project findings.",
    empty: "Artifact upload, proof retrieval and evidence inspection are planned.",
  },
  {
    slug: "activity",
    label: "Agent activity",
    icon: Activity,
    description: "Inspect persistent jobs and their tool calls.",
    empty: "The local MCP project lookup is available. Job tracking and analysis tools are planned.",
  },
  {
    slug: "settings",
    label: "Settings",
    icon: Settings,
    description: "Manage project configuration and access.",
    empty: "Project settings editing and user-level access controls are planned.",
  },
] as const;

export function workspaceSection(slug: (typeof sections)[number]["slug"]) {
  const section = sections.find((item) => item.slug === slug);
  if (!section) throw new Error(`Unknown workspace section: ${slug}`);
  return section;
}

export const navigation = [
  projectOverview,
  { href: "/datasets", label: "Datasets", icon: FolderOpen },
  ...sections.map(({ slug, label, icon }) => ({ href: `/${slug}`, label, icon })),
];
