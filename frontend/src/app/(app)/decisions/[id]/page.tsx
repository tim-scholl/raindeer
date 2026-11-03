import { Decision } from "./decision";

export default async function Page({ params }: PageProps<"/decisions/[id]">) {
  const { id } = await params;
  return <Decision id={id} />;
}
