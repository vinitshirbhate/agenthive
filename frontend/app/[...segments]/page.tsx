import { notFound } from "next/navigation";
import { Hive } from "@/components/hive";

export default async function Route({params}:{params:Promise<{segments:string[]}>}) {
  const {segments} = await params;
  const [root, id, section] = segments;
  const valid = (["discover", "security", "projects", "architecture"].includes(root) && segments.length === 1)
    || (root === "architecture" && id === "user-flow" && segments.length === 2)
    || (root === "agents" && id && segments.length === 2)
    || (root === "projects" && id && segments.length <= 3
      && (!section || ["brief","plan","team","workspace","review","delivery"].includes(section)));
  if (!valid) notFound();
  return <Hive segments={segments} />;
}
