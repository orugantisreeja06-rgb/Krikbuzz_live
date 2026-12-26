import { MatchCenter } from "@/components/MatchCenter";

type MatchPageProps = {
  params: Promise<{ id: string }>;
};

export default async function MatchPage({ params }: MatchPageProps) {
  const { id } = await params;

  return <MatchCenter matchId={id} />;
}
