local root = assert(arg[1], 'pass the path to the Ink Away plugin')
local provider = assert(arg[2], 'pass the path to calibre.lua')
package.path = root .. '/?.lua;' .. root .. '/?/init.lua;' .. package.path
package.preload['ink/l10n'] = function() return function(s) return s end end
package.preload['ink/sync/hash'] = function()
    return { file = function(path)
        local f = assert(io.open(path, 'rb')); local data = f:read('*a'); f:close()
        return data == 'ink' and 'digest' or 'bad', #data
    end }
end
local Json = require('ink/sync/json')
local Http = require('ink/sync/http')
local calls = {}
Http.transport = function(spec)
    calls[#calls + 1] = spec
    assert(spec.headers.Authorization == 'Bearer ' .. string.rep('t', 32))
    if spec.url:find('/files', 1, true) and spec.headers['X-Ink-After'] then
        assert(spec.headers['X-Ink-Generation'] == '1')
        return { code = 200, headers = {}, body = Json.encode({ entries = { { rel='two' } }, next=Json.null, generation='1' }) }
    elseif spec.url:find('/files', 1, true) then
        return { code = 200, headers = {}, body = Json.encode({ entries = { { rel='one' } }, next='one', generation='1' }) }
    elseif spec.method == 'PUT' then
        assert(spec.headers['X-Ink-Expected'] == 'revision-a')
        return { code = 409, headers = {}, body = '' }
    elseif spec.sink_file then
        local f = assert(io.open(spec.sink_file, 'wb')); f:write('ink'); f:close()
        return { code = 200, headers = { ['x-ink-hash']='digest', ['x-ink-revision']='revision-a' }, body='' }
    end
    return { code=200, headers={}, body=Json.encode({ id='1', name='Reader' }) }
end
local Calibre = assert(loadfile(provider))()
assert(Calibre.validServer('https://example.org/library'))
assert(not Calibre.validServer('http://example.org'))
assert(not Calibre.validServer('https://example.org@evil.invalid'))
local unsafe = Calibre.new({ server='https://example.org', refresh_token=string.rep('t',32)..'\r\nX: y' })
local bad, error = unsafe:accountInfo(); assert(not bad and error.code == 'IA-S201')
local client = Calibre.new({ server='https://example.org/library', refresh_token=string.rep('t', 32) })
assert(client:accountInfo().id == 'https://example.org/library:1')
local listing = assert(client:list(nil))
assert(listing.reset and #listing.entries == 2 and listing.entries[2].rel == 'two')
local path = os.tmpname()
local meta = assert(client:download('book/ink', nil, path))
assert(meta.rev == 'revision-a' and meta.hash == 'digest')
local result, err = client:upload(path, 'book/ink', 'revision-a')
assert(not result and err.code == 'IA-S305')
os.remove(path)
print('Calibre provider protocol checks passed')
