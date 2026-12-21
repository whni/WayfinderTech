// Use the desktop client's own OAuth store. Never export tokens or edit config.toml.
import {execFileSync,spawn} from 'node:child_process'
import {homedir} from 'node:os'
import {createInterface} from 'node:readline'
import {pathToFileURL} from 'node:url'
import {readFileSync,realpathSync} from 'node:fs'

const cli='/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex'
const endpoint='https://mcp.wayfindertea.com/mcp'
const options=['--enable','secret_auth_storage']
const envOptions={cwd:homedir(),stdio:['ignore','pipe','ignore'],timeout:30000}
const tools=new Set('lark_status intake inspect download transcribe cloud_quota report prepare review commit'.split(' ').map(x=>'wayfinder_'+x))
class Failure extends Error {}
function requireOK(ok,message){if(!ok)throw new Failure(message)}

// Show the server's own reason (e.g. 已有报告，请复用) so the user knows what to do next.
// Links are removed and length is capped so no private URL or long payload reaches the chat.
export function toolError(result){
  const text=String(result.content?.[0]?.text||'').trim()
  if(text==='访谈根目录中未找到此文件夹')return '已连接 Lark，但未在访谈根目录找到该文件夹。请核对链接、目录层级和访问权限。'
  if(text.includes('当前连接只允许自检'))return '授权仅允许自检，需本人重新连接并点击「授权并登录 Lark」。'
  if(result._meta?.['mcp/www_authenticate'])return 'Lark 授权已失效，需要本人重新登录。'
  const reason=text.replace(/https?:\/\/\S+/g,'[链接已隐藏]').replace(/\s+/g,' ').slice(0,300)
  return reason?'工具返回：'+reason:'工具返回错误，请检查资源权限和输入，先核对已完成部分。'
}

export function choose(entries){
  const matches=entries.filter(x=>x.transport?.url===endpoint)
  requireOK(matches.length<2,'检测到多个正式连接，先核对使用哪一个。')
  const match=matches[0]
  if(!match){
    requireOK(!entries.some(x=>x.name==='wayfinderai'),'同名服务指向其他地址，已停止。')
    return {name:'wayfinderai',args:['-c','mcp_servers.wayfinderai.url="'+endpoint+'"'],fresh:true}
  }
  requireOK(match.enabled && /^[a-zA-Z0-9_][a-zA-Z0-9_-]*$/.test(match.name),'连接已停用或名称异常，保留原设置。')
  return {name:match.name,args:[],fresh:false}
}

async function request({name,args},tool,input){
  const child=spawn(cli,[...options,...args,'app-server'],{cwd:homedir(),stdio:['pipe','pipe','ignore']})
  const lines=createInterface({input:child.stdout})[Symbol.asyncIterator]()
  child.on('error',()=>child.stdout.destroy())
  child.stdin.on('error',()=>child.kill())
  const timer=setTimeout(()=>child.kill(),120000)
  let id=0
  async function rpc(method,params){
    child.stdin.write(JSON.stringify({method,params,id:++id})+'\n')
    while(true){
      const line=await lines.next()
      requireOK(!line.done,'桌面客户端中断。先核对结果，不自动重试。')
      const message=JSON.parse(line.value)
      if(message.method && message.id!=null)throw new Failure('需要宿主交互确认，请用原生工具继续。')
      if(message.id!==id)continue
      requireOK(!message.error,'桌面客户端调用失败，请核对连接和任务状态。')
      return message.result
    }
  }
  try{
    await rpc('initialize',{clientInfo:{name:'wayfinder_desktop',version:'0.9.11'},capabilities:{experimentalApi:true}})
    const threadId=(await rpc('thread/start',{ephemeral:true})).thread.id
    const rows=(await rpc('mcpServerStatus/list',{threadId,serverName:name})).data
    const server=rows.find(x=>x.name===name)
    requireOK(server?.httpUrl===endpoint,'当前任务未发现对应的正式服务。')
    if(server.runtimeStatus==='authenticationRequired'||server.authStatus==='notLoggedIn')return {loginRequired:true}
    requireOK(server.runtimeStatus==='connected' && server.authStatus==='oAuth' && server.tools[tool],'工具未就绪，未发起调用。')
    const result=await rpc('mcpServer/tool/call',{threadId,server:name,tool,arguments:input})
    if(result.isError)throw new Failure(toolError(result))
    requireOK(result.structuredContent,'缺少结果，不能推断成功。')
    return {server:name,tool,result:result.structuredContent}
  }finally{
    clearTimeout(timer)
    child.stdin.end()
    child.kill()
  }
}

export async function run(mode,input,connection,invoke,login){
  const tool=mode==='check'?'wayfinder_lark_status':mode==='start'?'wayfinder_intake':mode
  requireOK(tools.has(tool),'不支持的工具名。')
  requireOK(input && typeof input==='object'&&!Array.isArray(input),'输入需为 JSON 对象。')
  if(mode==='start')requireOK(Object.keys(input).length===1 && /^https:\/\/[a-z0-9.-]+\.larksuite\.com\/drive\/folder\/[A-Za-z0-9]+(?:\?[^#\s]*)?$/.test(input.folder_url),'首次只传本人提供的 Lark 文件夹链接。')
  if(tool==='wayfinder_commit')requireOK(process.argv[3]==='--confirmed','正式写库需要明确确认。')
  const first=await invoke(connection,tool,input)
  if(!first.loginRequired)return first
  requireOK(mode==='start','当前连接需要登录。未自动重试或执行写入。')
  await login(connection)
  const second=await invoke(connection,tool,input)
  requireOK(!second.loginRequired,'未完成授权，已停止。')
  return second
}
if(process.argv[1] && import.meta.url===pathToFileURL(realpathSync(process.argv[1])).href){
  try{
    const mode=process.argv[2]||'check'
    const input=mode==='check'?{}:JSON.parse(readFileSync(0,'utf8'))
    const entries=JSON.parse(execFileSync(cli,[...options,'mcp','list','--json'],envOptions))
    const result=await run(mode,input,choose(entries),request,({name,args})=>{
      console.error('请在浏览器完成本人 Lark 授权，点击「授权并登录 Lark」。')
      try{execFileSync(cli,[...options,...args,'mcp','login',name,'--oauth-client-registration','dcr'],{cwd:homedir(),stdio:'ignore',timeout:300000})}
      catch{throw new Failure('桌面登录未完成或被取消，已停止。')}
    })
    console.log(JSON.stringify(result))
  }catch(e){
    console.error(e instanceof Failure?e.message:'无法执行桌面连接，请核对客户端、输入和运行权限。')
    process.exitCode=1
  }
}
