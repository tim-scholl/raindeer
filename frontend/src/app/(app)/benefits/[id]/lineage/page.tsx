import { BenefitLineage } from "./lineage";

export default async function Page({
  params,
}: PageProps<"/benefits/[id]/lineage">) {
  const { id } = await params;
  return <BenefitLineage id={id} />;
}
