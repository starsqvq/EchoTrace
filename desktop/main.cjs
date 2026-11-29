const {app,BrowserWindow,Menu,dialog,shell,session} = require('electron');
const fs = require('node:fs');
const path = require('node:path');
const {spawn} = require('node:child_process');
const {randomBytes} = require('node:crypto');
const readline = require('node:readline');
const {isAppUrl,externalUrl,resolveBackend,parseReady} = require('./runtime.cjs');

app.setName('EchoTrace');
// A test override is local-only and must be explicit. Normal launches use AppData.
if (process.env.ECHOTRACE_DESKTOP_TEST_ROOT) app.setPath('userData', path.resolve(process.env.ECHOTRACE_DESKTOP_TEST_ROOT));
let backend, window, origin, dataDir, quitting=false, stopped=false;
const token=randomBytes(32).toString('hex');
const userDir=app.getPath('userData');
fs.mkdirSync(userDir,{recursive:true});
const settingsPath=path.join(userDir,'desktop-settings.json');
let config={};
try { config=JSON.parse(fs.readFileSync(settingsPath,'utf8')); } catch { /* first launch */ }
dataDir=typeof config.dataDir==='string'&&path.isAbsolute(config.dataDir)?config.dataDir:path.join(userDir,'data');
const logsDir=path.join(userDir,'logs');
fs.mkdirSync(logsDir,{recursive:true});
const logPath=path.join(logsDir,'desktop.log');
if(fs.existsSync(logPath)&&fs.statSync(logPath).size>4*1024*1024) fs.renameSync(logPath,logPath+'.previous');
const log=fs.createWriteStream(logPath,{flags:'a'});
function record(message){log.write(`${new Date().toISOString()} ${message}\n`);}

function startBackend(){
  return new Promise((resolve,reject)=>{
    const executable=resolveBackend(app.isPackaged?process.resourcesPath:path.resolve(__dirname,'../build/desktop-backend/echotrace-backend/..'));
    // Development uses the same frozen sidecar as the installer.
    const binary=app.isPackaged?executable:path.resolve(__dirname,'../build/desktop-backend/echotrace-backend/echotrace-backend.exe');
    fs.mkdirSync(dataDir,{recursive:true});
    backend=spawn(binary,['--data-dir',dataDir],{cwd:userDir,windowsHide:true,stdio:['pipe','pipe','pipe'],env:{...process.env,ECHOTRACE_DESKTOP_TOKEN:token,PYTHONUTF8:'1'}});
    const timeout=setTimeout(()=>reject(new Error('后台启动超过90秒，请查看日志或检查数据目录是否被其他进程占用。')),90000);
    backend.once('error',error=>{clearTimeout(timeout);reject(error)});
    backend.once('exit',(code)=>{
      stopped=true;clearTimeout(timeout);record(`Backend exited: ${code}`);
      if(!origin)reject(new Error(`后台启动失败（${code}）。日志：${logPath}`));
      else if(!quitting){dialog.showErrorBox('EchoTrace 后台已停止',`请重新打开应用。日志位于：\n${logPath}`);app.quit()}
    });
    backend.stderr.on('data',chunk=>log.write(chunk));
    const lines=readline.createInterface({input:backend.stdout});
    lines.on('line',line=>{const ready=parseReady(line);if(ready){clearTimeout(timeout);origin=`http://127.0.0.1:${ready.port}`;resolve(origin)}else record(line)});
  });
}

async function stopBackend(){
  if(!backend||stopped)return;
  await new Promise(resolve=>{
    const done=()=>{clearTimeout(timer);resolve()};
    const timer=setTimeout(()=>{record('Backend shutdown deadline reached');backend.kill();resolve()},30000);
    backend.once('exit',done);
    backend.stdin.on('error',()=>{});
    backend.stdin.end('shutdown\n');
  });
}

async function changeDataDir(){
  const selected=await dialog.showOpenDialog(window,{title:'选择已有 EchoTrace 数据目录',properties:['openDirectory']});
  if(selected.canceled)return;
  const chosen=selected.filePaths[0];
  if(!fs.existsSync(path.join(chosen,'echotrace.db'))){await dialog.showMessageBox(window,{type:'info',message:'请选择直接包含 echotrace.db 的数据目录。',detail:'目录内通常还有 people、review 等子目录。'});return}
  const answer=await dialog.showMessageBox(window,{type:'question',buttons:['取消','切换并重启'],defaultId:0,cancelId:0,message:'使用这个已有数据目录？',detail:`${chosen}\n\n请先停止使用该目录的网页后端或其他 EchoTrace 实例。会直接使用原数据，不复制、不覆盖人物档案。`});
  if(answer.response!==1)return;
  fs.writeFileSync(settingsPath,JSON.stringify({dataDir:chosen},null,2));
  app.relaunch();app.quit();
}

function createWindow(){
  session.defaultSession.setPermissionRequestHandler((contents,permission,callback)=>callback(permission==='clipboard-sanitized-write'&&isAppUrl(contents.getURL(),origin)));
  session.defaultSession.setPermissionCheckHandler((contents,permission)=>permission==='clipboard-sanitized-write'&&!!contents&&isAppUrl(contents.getURL(),origin));
  session.defaultSession.webRequest.onBeforeSendHeaders({urls:[`${origin}/*`]},(details,callback)=>callback({requestHeaders:{...details.requestHeaders,'X-EchoTrace-Desktop':token}}));
  window=new BrowserWindow({width:1360,height:900,minWidth:760,minHeight:560,show:false,title:'EchoTrace',backgroundColor:'#101116',icon:path.join(__dirname,'assets/icon.png'),webPreferences:{nodeIntegration:false,contextIsolation:true,sandbox:true,webSecurity:true}});
  window.webContents.setWindowOpenHandler(({url})=>{if(externalUrl(url)&&!isAppUrl(url,origin))shell.openExternal(url).catch(error=>record(error.message));return {action:'deny'}});
  window.webContents.on('will-navigate',(event,url)=>{if(!isAppUrl(url,origin)){event.preventDefault();if(externalUrl(url))shell.openExternal(url).catch(error=>record(error.message))}});
  window.webContents.on('will-attach-webview',event=>event.preventDefault());
  session.defaultSession.on('will-download',(_event,item)=>item.setSaveDialogOptions({title:'保存 EchoTrace 导出文件'}));
  window.once('ready-to-show',()=>{if(!process.env.ECHOTRACE_DESKTOP_TEST_ROOT)window.show()});
  window.loadURL(origin).catch(error=>{record(error.message);dialog.showErrorBox('页面加载失败',error.message);app.quit()});
  Menu.setApplicationMenu(Menu.buildFromTemplate([
    {label:'文件',submenu:[{label:'打开当前数据目录',click:()=>shell.openPath(dataDir)},{label:'选择已有数据目录…',click:changeDataDir},{label:'打开日志目录',click:()=>shell.openPath(logsDir)},{type:'separator'},{role:'quit',label:'退出'}]},
    {label:'编辑',submenu:[{role:'undo',label:'撤销'},{role:'redo',label:'重做'},{type:'separator'},{role:'cut',label:'剪切'},{role:'copy',label:'复制'},{role:'paste',label:'粘贴'},{role:'selectAll',label:'全选'}]},
    {label:'查看',submenu:[{role:'reload',label:'刷新'},{role:'resetZoom',label:'实际大小'},{role:'zoomIn',label:'放大'},{role:'zoomOut',label:'缩小'},{role:'togglefullscreen',label:'全屏'}]},
    {label:'帮助',submenu:[{label:'项目主页',click:()=>shell.openExternal('https://github.com/starsqvq/EchoTrace')},{label:'关于',click:()=>dialog.showMessageBox(window,{message:`EchoTrace ${app.getVersion()}`,detail:'本地聊天归档、人物蒸馏与恋爱军师。\n使用你自行配置的模型服务。'})}]}
  ]));
}

if(!app.requestSingleInstanceLock())app.quit();
else{
  app.on('second-instance',()=>{if(window){if(window.isMinimized())window.restore();window.show();window.focus()}});
  app.whenReady().then(async()=>{
    try{
      await startBackend();createWindow();
      if(process.env.ECHOTRACE_DESKTOP_TEST_ROOT){
        window.webContents.once('did-finish-load',async()=>{
          try{
            const result=await window.webContents.executeJavaScript(`(async()=>{
              for(let attempt=0;attempt<100&&!document.getElementById('root')?.innerText.includes('还没有人物档案');attempt++)await new Promise(resolve=>setTimeout(resolve,100));
              const [health,contacts]=await Promise.all([fetch('/api/health').then(r=>r.json()),fetch('/api/contacts').then(r=>r.json())]);
              return {title:document.title,health:health.data.status,contacts:contacts.data.length,vectors:health.data.vectors.sqlite_vec,rendered:document.getElementById('root')?.innerText.includes('还没有人物档案')};
            })()`);
            fs.writeFileSync(path.join(userDir,'smoke-window.png'),(await window.webContents.capturePage()).toPNG());
            fs.writeFileSync(path.join(userDir,'smoke-result.json'),JSON.stringify({...result,backendPid:backend.pid,origin,packaged:app.isPackaged}));
          }catch(error){record(error.stack);fs.writeFileSync(path.join(userDir,'smoke-error.txt'),error.message)}
          app.quit();
        });
      }
    }catch(error){record(error.stack);if(!process.env.ECHOTRACE_DESKTOP_TEST_ROOT)dialog.showErrorBox('EchoTrace 无法启动',`${error.message}\n\n日志：${logPath}`);await stopBackend();app.exit(1)}
  });
  app.on('window-all-closed',()=>app.quit());
  app.on('before-quit',event=>{if(stopped||!backend)return;event.preventDefault();if(quitting)return;quitting=true;stopBackend().finally(()=>app.exit(0))});
}
