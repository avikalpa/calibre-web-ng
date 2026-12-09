-- Headless test of connecting from a file instead of typing the token.
-- Usage (in KOReader's LuaJIT): luajit test-connect-file.lua <patched plugin dir> <koreader dir>
local root, koreader = assert(arg[1], 'pass the patched Ink Away plugin directory'), assert(arg[2], 'pass the KOReader directory')
package.path = root .. '/?.lua;' .. root .. '/?/init.lua;' .. koreader .. '/common/?.lua;' .. koreader .. '/frontend/?.lua;' .. package.path
package.preload['ink/l10n'] = function() return function(s) return s end end
package.loaded['socketutil'] = { set_timeout = function() end, reset_timeout = function() end }

local Http = require('ink/sync/http')
local Json = require('ink/sync/json')
local Storage = require('ink/storage')
local Manager = require('ink/sync/manager')
local Account = require('ink/sync/account')

local tmp = os.tmpname(); os.remove(tmp); assert(os.execute('mkdir -p ' .. tmp))
Storage.dataDir = function() return tmp end
local dir = Manager.dir()
local file = dir .. '/calibre-connect.txt'
local token = string.rep('a', 43)
local requests = {}
Http.transport = function(spec)
    requests[#requests + 1] = spec
    assert(spec.headers.Authorization == 'Bearer ' .. token, 'wrong token sent')
    return { code = 200, headers = {}, body = Json.encode({ id = '1', name = 'Reader' }) }
end
local function write(text) local f = assert(io.open(file, 'wb')); f:write(text); f:close() end
local function exists() local f = io.open(file, 'rb'); if f then f:close() end return f ~= nil end

-- no file: nothing happens and the typed sign-in can follow
local who, err = Manager.connectCalibreFromFile()
assert(who == nil and err == nil, 'no file must be a quiet no-op')
assert(#requests == 0)

-- a bad file is refused and kept, so the owner can fix it
write('https://library.example/ ' .. token .. ' surprise\n')
who, err = Manager.connectCalibreFromFile()
assert(not who and err, 'extra words must be refused')
assert(exists(), 'a refused file must be kept')
write('https://library.example/\n')
who, err = Manager.connectCalibreFromFile()
assert(not who and err and exists(), 'a missing token must be refused')
write('http://library.example/ ' .. token .. '\n')
who, err = Manager.connectCalibreFromFile()
assert(not who and err and exists(), 'plain http must be refused')
write('https://library.example/ short\n')
who, err = Manager.connectCalibreFromFile()
assert(not who and err and exists(), 'a short token must be refused')
assert(#requests == 0, 'nothing may be sent for an invalid file')
assert(Account.load(dir) == nil, 'no account may be saved for an invalid file')

-- address and token on one line, or on two lines, both work, and the file is then removed
for _, text in ipairs({ 'https://library.example/ ' .. token .. '\n', '  https://library.example/\n' .. token .. '  \n\n' }) do
    write(text)
    who, err = Manager.connectCalibreFromFile()
    assert(who, 'valid file must connect: ' .. tostring(err and err.code))
    assert(not exists(), 'the token file must be removed after connecting')
    local account = assert(Account.load(dir))
    assert(account.provider == 'calibre' and account.server == 'https://library.example' and account.refresh_token == token)
    Account.clear(dir)
end

-- a server that rejects the token leaves the file in place
Http.transport = function() return { code = 401, headers = {}, body = '' } end
write('https://library.example/ ' .. token .. '\n')
who, err = Manager.connectCalibreFromFile()
assert(not who and err and exists(), 'a rejected token must keep the file')

os.execute('rm -rf ' .. tmp)
print('connect-from-file: ok')
