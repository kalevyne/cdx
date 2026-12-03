import {
  AlertTriangle,
  CheckCircle2,
  ChevronRight,
  Circle,
  ExternalLink,
  Folder,
  FolderPlus,
  KeyRound,
  Link2,
  Lock,
  Wallet,
} from 'lucide-react'
import { type FormEvent, type ReactNode, useState } from 'react'
import { Link, useSearchParams } from 'react-router'

import { ApiError, startBoxConnect } from '@/api/client'
import {
  useChooseDashboardRoot,
  useCreateVehicle,
  useGenerateWallet,
  useLockSetup,
  useSetupBoxFolder,
  useSetupStatus,
  useUnlockSetup,
} from '@/api/queries'
import type { CheckState, SetupStatus } from '@/api/types'
import { Logo } from '@/components/Logo'
import { ErrorState, LoadingRows } from '@/components/StateViews'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button, buttonVariants } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input, Label } from '@/components/ui/input'
import { cn } from '@/lib/utils'

// Set by the backend's /api/box/oauth/callback redirect.
const BOX_RESULTS: Record<string, { title: string; description: string; error: boolean }> = {
  connected: { title: 'Box connected', description: 'CDX can now read and write the Dashboard folder.', error: false },
  cancelled: { title: "Box connection didn't complete", description: 'It was cancelled or expired. Try again.', error: true },
  failed: { title: 'Box refused the connection', description: 'Check the Box app keys and Redirect URIs, then try again.', error: true },
  locked: { title: 'Setup was locked', description: 'Enter the setup code again, then reconnect Box.', error: true },
}

/** First-time setup: everything a new deployment needs besides its keys. */
export function SetupPage() {
  const status = useSetupStatus()
  const locked = status.error instanceof ApiError && status.error.status === 403

  return (
    <div className="min-h-svh bg-muted/30 px-4 py-8">
      <div className="mx-auto flex max-w-3xl flex-col gap-6">
        <header className="flex flex-col gap-3">
          <Logo />
          <div>
            <h1 className="text-2xl font-semibold tracking-tight">Set up CDX</h1>
            <p className="text-sm text-muted-foreground">
              Connect Box, choose the folder CDX owns, create the vehicle folders and set up the XRPL wallet.
              Keys stay in the server's environment; everything else is done here.
            </p>
          </div>
        </header>
        {locked ? (
          <UnlockCard />
        ) : status.isPending ? (
          <LoadingRows rows={6} />
        ) : status.isError ? (
          <ErrorState error={status.error} title="Can't load the setup checklist" />
        ) : (
          <Checklist status={status.data} />
        )}
      </div>
    </div>
  )
}

function UnlockCard() {
  const unlock = useUnlockSetup()
  const [code, setCode] = useState('')

  function submit(event: FormEvent) {
    event.preventDefault()
    if (code.trim()) unlock.mutate(code)
  }

  return (
    <Card className="max-w-md">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <KeyRound className="size-4" aria-hidden /> Enter the setup code
        </CardTitle>
        <CardDescription>
          The server prints it in its log when it starts, and <code>python -m scripts.doctor</code> shows it
          too. Only people who run the server can change how CDX is set up.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={submit} className="flex flex-col gap-3">
          <Label htmlFor="setup-code">Setup code</Label>
          <Input
            id="setup-code"
            value={code}
            onChange={(event) => setCode(event.target.value)}
            placeholder="XXXX-XXXX-XXXX"
            autoComplete="off"
            className="font-mono"
          />
          {unlock.error && <p className="text-sm text-destructive">{unlock.error.message}</p>}
          <Button type="submit" disabled={unlock.isPending} className="self-start">
            Unlock setup
          </Button>
        </form>
      </CardContent>
    </Card>
  )
}

function Checklist({ status }: { status: SetupStatus }) {
  const [params] = useSearchParams()
  const boxResult = BOX_RESULTS[params.get('box') ?? params.get('box_error') ?? '']
  const lock = useLockSetup()
  const boxOk = status.box_connection.state === 'ok'
  const rootOk = status.dashboard_root.state === 'ok'

  return (
    <div className="flex flex-col gap-4">
      {boxResult && (
        <Alert variant={boxResult.error ? 'destructive' : 'default'}>
          {boxResult.error ? <AlertTriangle aria-hidden /> : <CheckCircle2 aria-hidden />}
          <AlertTitle>{boxResult.title}</AlertTitle>
          <AlertDescription>{boxResult.description}</AlertDescription>
        </Alert>
      )}

      <Step number={1} title="Box app" state={status.box_app.state} detail={status.box_app.detail}>
        <p className="text-sm text-muted-foreground">
          Register both of these as Redirect URIs on the Box app (Developer Console → Configuration):
        </p>
        <ul className="flex flex-col gap-1">
          {status.box_app.redirect_uris.map((uri) => (
            <li key={uri}>
              <code className="rounded bg-muted px-1.5 py-0.5 text-xs break-all">{uri}</code>
            </li>
          ))}
        </ul>
      </Step>

      <Step number={2} title="Connect Box" state={status.box_connection.state} detail={status.box_connection.detail}>
        <p className="text-sm text-muted-foreground">
          CDX reads and writes files as one Box account. Log in with an account that can see CalSol's folders.
        </p>
        <Button variant={boxOk ? 'outline' : 'default'} className="self-start" onClick={startBoxConnect}>
          <Link2 aria-hidden /> {boxOk ? 'Reconnect Box' : 'Connect Box account'}
        </Button>
      </Step>

      <Step
        number={3}
        title="Dashboard root folder"
        state={status.dashboard_root.state}
        detail={status.dashboard_root.detail}
      >
        {status.dashboard_root.source === 'environment' ? (
          <p className="text-sm text-muted-foreground">
            Set by <code>BOX_DASHBOARD_ROOT_FOLDER_ID</code> in the server's environment; change it there.
          </p>
        ) : boxOk ? (
          <RootFolderChoice currentId={status.dashboard_root.folder?.id} />
        ) : (
          <p className="text-sm text-muted-foreground">Connect Box first.</p>
        )}
      </Step>

      <Step
        number={4}
        title="Vehicle folders"
        state={status.folder_layout.state}
        detail={status.folder_layout.detail}
      >
        {rootOk ? (
          <VehicleForm />
        ) : (
          <p className="text-sm text-muted-foreground">Choose the Dashboard root folder first.</p>
        )}
      </Step>

      <Step
        number={5}
        title="XRPL wallet"
        state={status.xrpl.state}
        detail={status.xrpl.detail}
        badge={<Badge variant={status.xrpl.network === 'mainnet' ? 'default' : 'secondary'}>{status.xrpl.network}</Badge>}
      >
        <WalletDetails xrpl={status.xrpl} />
      </Step>

      <Step number={6} title="Database" state={status.database.state} detail={status.database.detail} />

      <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
        {status.ready ? (
          <p className="flex items-center gap-2 text-sm font-medium text-emerald-700 dark:text-emerald-400">
            <CheckCircle2 className="size-4" aria-hidden /> CDX is ready.
          </p>
        ) : (
          <p className="text-sm text-muted-foreground">Finish the steps above; this page re-checks each one live.</p>
        )}
        <div className="flex gap-2">
          <Button variant="ghost" onClick={() => lock.mutate()} disabled={lock.isPending}>
            <Lock aria-hidden /> Lock setup
          </Button>
          <Link to="/" className={buttonVariants({ variant: status.ready ? 'default' : 'outline' })}>
            Go to the dashboard
          </Link>
        </div>
      </div>
    </div>
  )
}

function Step({
  number,
  title,
  state,
  detail,
  badge,
  children,
}: {
  number: number
  title: string
  state: CheckState
  detail: string
  badge?: ReactNode
  children?: ReactNode
}) {
  return (
    <Card>
      <CardHeader className="flex flex-row items-start gap-3">
        <StateIcon state={state} />
        <div className="flex min-w-0 flex-col gap-1">
          <CardTitle className="flex items-center gap-2">
            {number}. {title} {badge}
          </CardTitle>
          <CardDescription className={cn(state === 'error' && 'text-destructive')}>{detail}</CardDescription>
        </div>
      </CardHeader>
      {children && <CardContent className="flex flex-col gap-3 pl-12">{children}</CardContent>}
    </Card>
  )
}

function StateIcon({ state }: { state: CheckState }) {
  if (state === 'ok') {
    return <CheckCircle2 className="mt-0.5 size-5 shrink-0 text-emerald-600" aria-label="Done" />
  }
  if (state === 'error') {
    return <AlertTriangle className="mt-0.5 size-5 shrink-0 text-destructive" aria-label="Needs attention" />
  }
  return <Circle className="mt-0.5 size-5 shrink-0 text-muted-foreground" aria-label="To do" />
}

/** The picker, collapsed behind "Change folder" once a root is chosen. */
function RootFolderChoice({ currentId }: { currentId?: string | null }) {
  const [changing, setChanging] = useState(false)
  if (currentId && !changing) {
    return (
      <Button variant="outline" className="self-start" onClick={() => setChanging(true)}>
        <Folder aria-hidden /> Change folder
      </Button>
    )
  }
  return <RootFolderPicker currentId={currentId} onChosen={() => setChanging(false)} />
}

/** Browse the connected account's folders and pick (or create) the Dashboard root. */
function RootFolderPicker({ currentId, onChosen }: { currentId?: string | null; onChosen: () => void }) {
  const [folderId, setFolderId] = useState('0')
  const [newName, setNewName] = useState('CDX')
  const listing = useSetupBoxFolder(folderId)
  const choose = useChooseDashboardRoot()

  return (
    <div className="flex flex-col gap-3">
      <div className="rounded-lg border">
        <div className="flex flex-wrap items-center gap-1 border-b px-3 py-2 text-sm">
          {listing.data &&
            [...listing.data.path, { id: listing.data.id, name: listing.data.name }].map((folder, index, all) => (
              <span key={folder.id} className="flex items-center gap-1">
                {index > 0 && <ChevronRight className="size-3 text-muted-foreground" aria-hidden />}
                {index < all.length - 1 ? (
                  <button type="button" className="text-primary hover:underline" onClick={() => setFolderId(folder.id)}>
                    {folder.name}
                  </button>
                ) : (
                  <span className="font-medium">{folder.name}</span>
                )}
              </span>
            ))}
        </div>
        <div className="max-h-56 overflow-y-auto p-1">
          {listing.isPending ? (
            <LoadingRows rows={3} />
          ) : listing.isError ? (
            <ErrorState error={listing.error} title="Can't list Box folders" />
          ) : listing.data.items.length === 0 ? (
            <p className="px-2 py-3 text-sm text-muted-foreground">No subfolders here.</p>
          ) : (
            listing.data.items.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => setFolderId(item.id)}
                className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-sm hover:bg-muted"
              >
                <Folder className="size-4 text-amber-500" aria-hidden />
                <span className="truncate">{item.name}</span>
                {item.id === currentId && <Badge variant="success">Current root</Badge>}
              </button>
            ))
          )}
        </div>
      </div>
      <Button
        className="self-start"
        disabled={folderId === '0' || folderId === currentId || choose.isPending || !listing.data}
        onClick={() => choose.mutate({ folder_id: folderId }, { onSuccess: onChosen })}
      >
        Use “{folderId === '0' ? '…' : listing.data?.name}” as the Dashboard root
      </Button>
      <form
        className="flex flex-wrap items-end gap-2"
        onSubmit={(event) => {
          event.preventDefault()
          if (newName.trim()) choose.mutate({ create_name: newName }, { onSuccess: onChosen })
        }}
      >
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="new-root">Or create a new folder in All Files</Label>
          <Input id="new-root" value={newName} onChange={(event) => setNewName(event.target.value)} className="w-56" />
        </div>
        <Button type="submit" variant="outline" disabled={choose.isPending}>
          <FolderPlus aria-hidden /> Create and use it
        </Button>
      </form>
      {choose.error && <p className="text-sm text-destructive">{choose.error.message}</p>}
    </div>
  )
}

function VehicleForm() {
  const [name, setName] = useState('')
  const create = useCreateVehicle()

  return (
    <form
      className="flex flex-col gap-2"
      onSubmit={(event) => {
        event.preventDefault()
        if (name.trim()) create.mutate(name, { onSuccess: () => setName('') })
      }}
    >
      <Label htmlFor="vehicle-name">Vehicle name</Label>
      <p className="text-xs text-muted-foreground">
        Creates a folder per subteam with CAD and Design Reviews inside. Safe to repeat: existing folders are kept.
      </p>
      <div className="flex flex-wrap gap-2">
        <Input
          id="vehicle-name"
          value={name}
          onChange={(event) => setName(event.target.value)}
          placeholder="e.g. Zephyr"
          className="w-56"
        />
        <Button type="submit" disabled={create.isPending || !name.trim()}>
          <FolderPlus aria-hidden /> {create.isPending ? 'Creating…' : 'Create folders'}
        </Button>
      </div>
      {create.error && <p className="text-sm text-destructive">{create.error.message}</p>}
    </form>
  )
}

function WalletDetails({ xrpl }: { xrpl: SetupStatus['xrpl'] }) {
  const generate = useGenerateWallet()

  return (
    <div className="flex flex-col gap-3">
      {xrpl.address && (
        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
          <dt className="text-muted-foreground">Address</dt>
          <dd className="flex items-center gap-1 font-mono text-xs break-all">
            {xrpl.address}
            {xrpl.explorer_url && (
              <a href={xrpl.explorer_url} target="_blank" rel="noreferrer" className="text-primary">
                <ExternalLink className="size-3" aria-label="(opens XRPL explorer)" />
              </a>
            )}
          </dd>
          <dt className="text-muted-foreground">Balance</dt>
          <dd>{xrpl.balance_xrp ?? '0'} XRP</dd>
        </dl>
      )}
      {xrpl.can_generate_wallet && (
        <>
          <p className="text-sm text-muted-foreground">
            Testnet XRP is free: CDX can create a wallet and fund it from the public testnet faucet.
          </p>
          <Button className="self-start" disabled={generate.isPending} onClick={() => generate.mutate()}>
            <Wallet aria-hidden /> {generate.isPending ? 'Funding from the faucet…' : 'Generate a testnet wallet'}
          </Button>
        </>
      )}
      {xrpl.network === 'mainnet' && !xrpl.address && (
        <p className="text-sm text-muted-foreground">
          Set <code>XRPL_MAINNET_WALLET_SEED</code> in the server's environment to a funded wallet's seed, then restart.
        </p>
      )}
      {generate.error && <p className="text-sm text-destructive">{generate.error.message}</p>}
    </div>
  )
}
