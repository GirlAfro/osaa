import { Alert, Badge, Container, Group, Loader, Paper, Stack, Text, Title } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'

import { fetchHealth } from '../api/health'

export function HomePage() {
  const health = useQuery({ queryKey: ['health'], queryFn: fetchHealth })

  return (
    <main className="page-shell">
      <Container size="md" className="page-content">
        <header className="topbar">
          <span className="brand-mark" aria-hidden="true">O</span>
          <Text className="brand-label">FIELDWORK / PCI DSS</Text>
        </header>
        <Stack gap="xl" className="intro">
          <Text className="eyebrow">ASSESSMENT WORKSPACE</Text>
          <Title order={1}>OSAA – OnSite Assessment Assistant</Title>
          <Text className="intro-copy">A focused workspace for onsite assessment activity.</Text>
        </Stack>
        <Paper className="health-panel" radius="sm" withBorder>
          <Group justify="space-between" align="center">
            <div>
              <Text fw={600}>Backend connection</Text>
              <Text size="sm" c="dimmed">API health check</Text>
            </div>
            {health.isPending ? (
              <Group gap="xs"><Loader size="xs" /><Text size="sm">Checking</Text></Group>
            ) : health.isError ? (
              <Badge color="red" variant="light">Unavailable</Badge>
            ) : (
              <Badge color="teal" variant="light">{health.data.status}</Badge>
            )}
          </Group>
          {health.isError && (
            <Alert color="red" variant="light" mt="md" title="Health check failed">
              {health.error.message}
            </Alert>
          )}
        </Paper>
      </Container>
    </main>
  )
}